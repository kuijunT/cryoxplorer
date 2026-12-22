"""Per-shard checkpoints, adaptive AP calls and experiment-wide first result."""

from __future__ import annotations

import json
import math
import os
import stat
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from cryoxplorer.locking import file_lock, lock_is_held
from cryoxplorer.optimization.planning import CHUNKS, assigned_gpu, unit_lock
from cryoxplorer.paths import contains_symlink
from cryoxplorer.store import cached_progress, checkpoint, commit_path, now, validate_commit, write_json
from cryoxplorer.store.manifest import RunSnapshot


def intervals_union(intervals):
    """Merge UTC execution intervals. Parallel time contributes once to wall seconds."""
    merged = []
    for start, end in sorted(intervals):
        if not all(math.isfinite(x) for x in (start, end)) or start > end:
            raise ValueError("Invalid worker interval")
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def next_chunk(size: int, seconds: float, failed: int, reason: str) -> int:
    """Aim for 30–60 s without responding to one long batch with an unbounded jump."""
    index = CHUNKS.index(size)
    if reason in {"candidate_timeout", "divergence"} or failed * 2 >= size or seconds > 60:
        return CHUNKS[max(0, index - 1)]
    if seconds < 30 and not failed:
        return CHUNKS[min(len(CHUNKS) - 1, index + 1)]
    return size


def _get(path: Path) -> dict:
    if path.is_symlink():
        raise ValueError("Unsafe performance record")
    return json.loads(path.read_text()) if path.is_file() else {}


def _publish_once(path: Path, proposed: dict) -> dict:
    """Publish a complete immutable marker without replacing a winner on another node.

    An NFS client may cache ENOENT past release of a lock on a different file.
    A hard link tests the name and publishes the prepared inode in one server
    operation. On a lost race we read the winner directly, without a stat probe.
    """
    try:
        write_json(path, proposed, exclusive=True)
    except FileExistsError:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as handle:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError("Expected a regular election record")
            return json.load(handle)
    return proposed


def _combine(parts, total, first):
    counts = Counter()
    init = Counter()
    sizes = Counter()
    spans = []
    for item in parts:
        counts.update(item.get("statuses", {}))
        init.update(item.get("initialization", {}))
        sizes.update(item.get("sizes", {}))
        spans.extend(item.get("intervals", []))
    live = [item for item in parts if item.get("status") == "RUNNING"]
    elapsed = sum(b - a for a, b in intervals_union(spans))
    attempted = sum(counts.values())
    complete = all(item.get("status") == "DONE" for item in parts)
    status = "DONE" if complete and attempted == total else "RUNNING"
    reason = "count_reached" if status == "DONE" else ""
    if not live and not complete:
        for label in ("FAILED", "STOPPED", "PENDING"):
            row = next((p for p in parts if p.get("status", "PENDING") == label), None)
            if row is not None:
                status, reason = label, row.get("reason", "")
                break
    samples = [r for p in parts for r in p.get("recent", []) if not r.get("priority")]
    by_atoms = {}
    mixed = 0
    for sample in samples:
        counts_in_batch = set(sample.get("atom_counts", ()))
        # AP exposes a single time for a whole batch. Do not invent per-size
        # timing by assigning all atoms the same cost within a mixed batch.
        if len(counts_in_batch) != 1 or None in counts_in_batch:
            mixed += sample["attempted"]
            continue
        key = str(next(iter(counts_in_batch)))
        group = by_atoms.setdefault(key, dict(attempted=0, converged=0, worker_seconds=0.0))
        group["attempted"] += sample["attempted"]
        group["converged"] += sample["converged"]
        group["worker_seconds"] += sample["seconds"]
    attempts = sum(s["attempted"] for s in samples)
    seconds = sum(s["seconds"] for s in samples)
    steady = sum(s["converged"] for s in samples)
    speed = attempts / seconds if seconds > 0 else 0
    # Independent array slots are not necessarily simultaneous. Multiplying
    # by the number of completed shards overstates serial GPU allocations.
    observed = [(s["end"] - s["seconds"], s["end"]) for s in samples if s.get("end")]
    measured = sum(b - a for a, b in intervals_union(observed)) if len(observed) == len(samples) else seconds
    remaining = None
    if attempted >= total:
        remaining = 0
    elif speed and attempts >= 3 and live:
        remaining = (total - attempted) / (speed * len(live))
    profile = {
        "parts": len(parts),
        "active": len(live),
        "chunks": [p.get("active_chunk") or p.get("chunk") for p in live],
        "threads": [p.get("threads", 1) for p in live],
        "initialization": dict(init),
        "sizes": dict(sizes),
        "first": first or None,
        "converged_hour": 3600 * counts["CONVERGED"] / elapsed if elapsed else None,
        "steady_hour": 3600 * steady / measured if measured else None,
        "steady_samples": attempts,
        "by_atoms": by_atoms,
        "mixed_attempts": mixed,
        "remaining_s": remaining,
        "hardware_changed": any(p.get("hardware_changed") for p in parts),
    }
    return (
        dict(
            attempted=attempted,
            converged=counts["CONVERGED"],
            failed=attempted - counts["CONVERGED"],
            generated=0,
            statuses=dict(counts),
            next_attempt=min(
                (p["next_attempt"] for p in parts if p.get("status") != "DONE" and "next_attempt" in p),
                default=total + 1,
            ),
            cpu_seconds=sum(p.get("cpu_seconds", 0) for p in parts),
            ap_seconds=sum(p.get("ap_seconds", 0) for p in parts),
            wall_seconds=elapsed,
            performance=profile,
        ),
        status,
        reason,
    )


class Shard:
    """Track one disjoint attempt interval while publishing a single formula summary."""

    def __init__(self, directory: Path, record: dict, unit: dict, *, snapshot: RunSnapshot | None = None):
        self.directory, self.root = directory, directory.parent
        self.snapshot = snapshot
        self.unit = unit
        self.changed = record.get("hardware_changed", False)
        self.plan = record["spec"]["optimization"]
        self.system = self.plan["systems"][unit["system"]]
        self.part = directory / "parts" / str(unit["part"])
        self.work = directory / f".work-{unit['part']}"
        self.first = self.root / ".first.json"
        self.guard = self.root / ".locks" / "first.lock"
        self.summary_lock = self.root / ".locks" / f"{directory.name}.summary.lock"
        if contains_symlink(self.part, self.work, self.guard, self.summary_lock, self.first, directory / "records"):
            raise ValueError("Unsafe automatic workspace")
        self.part.mkdir(parents=True, exist_ok=True)
        self.started = time.time()
        self.tick = time.monotonic()
        with file_lock(self.guard):
            owner = self.root / ".leader.json"
            info = _get(owner)
            if not info:
                info = _publish_once(owner, {"started": self.started, "unit": unit})
        self.leader = info["unit"] == unit
        self.origin = info["started"]
        self.first_record = _get(self.first)
        previous = cached_progress(self.part)
        self.spans = previous.get("intervals", [])
        self.initialization = Counter(previous.get("initialization", {}))
        self.recent = previous.get("recent", [])
        self.sizes = Counter()
        self.atom_counts = {}
        self.threads = unit["threads"]
        self.chunk = previous.get("chunk", 10 if self.plan["gpu_budget"] else 5)
        self.chunk = self.chunk if self.chunk in CHUNKS else 2
        self.committed = set()
        self.statuses = {}
        self.cursor = unit["start"]
        self.priority = False

    def reconcile(self, record: dict) -> dict:
        """Rebuild the shard from verified commits. Higher attempts never hide a hole."""
        from cryoxplorer.workflow.ingest import _add_counter

        counters = dict(
            attempted=0,
            converged=0,
            failed=0,
            generated=0,
            statuses={},
            next_attempt=self.cursor,
            cpu_seconds=0.0,
            ap_seconds=0.0,
            _shard=self,
        )
        records = self.directory / "records"
        if not records.is_dir():
            return counters
        for number in range(self.cursor, self.unit["end"] + 1):
            path = commit_path(self.directory, number)
            if path.is_symlink():
                raise ValueError("Unsafe candidate record")
            if not path.exists():
                continue
            row = _get(path)
            if path != commit_path(self.directory, row["attempt"]):
                raise ValueError("Candidate filename mismatch")
            validate_commit(self.directory, row, manifest=record)
            _add_counter(counters, row)
        return counters

    def committed_row(self, row):
        """Elect the first verified, converged candidate across all systems and nodes."""
        self.committed.add(row["attempt"])
        self.statuses[row["attempt"]] = row["status"]
        if "atom_count" in row:
            self.sizes[str(row["atom_count"])] += 1
            self.atom_counts[row["attempt"]] = row["atom_count"]
        if row["status"] != "CONVERGED" or self.first_record:
            return
        manifest = self.snapshot.read(self.root) if self.snapshot else None
        validate_commit(self.directory, row, manifest=manifest)
        with file_lock(self.guard):
            self.first_record = _get(self.first)
            if not self.first_record:
                proposed = dict(
                    task=self.directory.name,
                    attempt=row["attempt"],
                    committed=row["committed_at"],
                    verified=now(),
                    seconds=max(0, time.time() - self.origin),
                )
                self.first_record = _publish_once(self.first, proposed)

    def batch(self, remaining: float | None) -> tuple[int, int]:
        """Claim a contiguous gap only within this immutable shard."""
        while self.cursor in self.committed:
            self.cursor += 1
        if self.cursor > self.unit["end"]:
            raise ValueError("Attempt count exceeds reserved interval")
        self.first_record = self.first_record or _get(self.first)
        self.priority = self.leader and not self.first_record and len(self.committed) < 3
        self.threads = self.unit["threads"]
        if self.priority and not self.changed:
            self.threads = self.unit.get("startup_threads", self.threads)
        if self.leader and not self.first_record and len(self.committed) == 3:
            self.chunk = 2
        size = 1 if self.priority else self.chunk
        if remaining is not None:
            seconds = sum(s["seconds"] for s in self.recent)
            n = sum(s["attempted"] for s in self.recent)
            maximum = int(remaining * n / seconds) if n and seconds else 1 if remaining < 30 else size
            size = max((c for c in CHUNKS if c <= min(size, maximum)), default=0)
        size = min(size, self.unit["end"] + 1 - self.cursor)
        for offset in range(1, size):
            if self.cursor + offset in self.committed:
                size = offset
                break
        return self.cursor, size

    def observe(self, outcome, batch, failures):
        """Record AP timing, cache evidence, selected batch and actual thread count."""
        initial = outcome.get("initialization", [])
        for event in initial:
            self.initialization[f"{event['kind']}_{event['status']}"] += 1
            self.initialization[f"{event['kind']}_seconds"] += event["seconds"]
            if "wait_seconds" in event:
                self.initialization["jit_wait_seconds"] += event["wait_seconds"]
        size = batch["size"]
        prev = self.chunk
        cold = any(
            event["status"] in {"built", "private"} or event.get("reason") in {"concurrent_build", "waited_for_builder"}
            for event in initial
        )
        statuses = [self.statuses.get(i) for i in range(batch["start"], batch["start"] + size)]
        atoms = [self.atom_counts.get(i) for i in range(batch["start"], batch["start"] + size)]
        peak = outcome.get("peak_rss_mb", 0) * 2**20
        retry = bool(batch.get("retry"))
        warm = (
            not cold
            and not retry
            and not outcome["returncode"]
            and not outcome["interrupted"]
            and all(statuses)
            and outcome["elapsed_seconds"] > 0
        )
        if warm:
            finished = (
                datetime.fromisoformat(outcome["finished_at"]).timestamp()
                if outcome.get("finished_at")
                else time.time()
            )
            self.recent = [
                *self.recent[-4:],
                dict(
                    attempted=size,
                    converged=statuses.count("CONVERGED"),
                    seconds=outcome["elapsed_seconds"],
                    end=finished,
                    priority=self.priority,
                    atom_counts=atoms,
                ),
            ]
        change = "steady"
        # When a warm small system is almost finished, avoid a second AP
        # initialization for the few items beyond the normal five-item batch.
        left = self.unit["end"] - batch["start"] - size + 1
        if (
            self.priority
            and warm
            and statuses == ["CONVERGED"]
            and prev == 5
            and 6 < left <= 10
            and outcome["elapsed_seconds"] < 8
        ):
            self.chunk = 10
        if not self.priority and not retry and not outcome["interrupted"]:
            if size == prev and not cold:
                self.chunk = next_chunk(prev, outcome["elapsed_seconds"], failures, outcome["reason"])
            elif outcome["reason"] in {"candidate_timeout", "divergence"}:
                self.chunk = 1
        if outcome["interrupted"]:
            change = "interrupted"
        elif peak > self.plan["memory_per_worker"] * 0.8:
            self.chunk = CHUNKS[max(0, CHUNKS.index(prev) - 1)]
            change = "memory_pressure"
        elif retry:
            change = "retry"
        elif self.priority:
            change = "warm_tail" if self.chunk > prev else "first_result"
        elif self.chunk < prev:
            change = outcome["reason"] or ("failures" if failures else "slow_batch")
        elif self.chunk > prev:
            change = "fast_batch"
        elif cold:
            change = "warming"
        elif size < prev:
            change = "remaining_work_or_time"
        row = {
            "at": now(),
            "node": os.uname().nodename,
            "start": batch["start"],
            "size": size,
            "priority": self.priority,
            "retry": retry,
            "warm": warm,
            "next": self.chunk,
            "threads": self.threads,
            "atom_counts": atoms,
            "rss_mib": outcome.get("peak_rss_mb"),
            "failures": failures,
            "seconds": outcome["elapsed_seconds"],
            "reason": outcome["reason"],
            "initialization": initial,
            "decision": change,
            "hardware_changed": self.changed,
        }
        log = self.part / "performance.jsonl"
        if log.is_symlink():
            raise ValueError("Unsafe performance log")
        with log.open("a") as stream:
            stream.write(json.dumps(row, allow_nan=False) + "\n")

    def save(self, counters, status, reason, activity):
        """Publish a shard checkpoint and reduce wall time and counters under one lock."""
        elapsed = time.monotonic() - self.tick
        while self.cursor in self.committed:
            self.cursor += 1
        progress = {k: v for k, v in counters.items() if k != "_shard"}
        progress.update(
            status=status,
            reason=reason,
            updated_at=now(),
            next_attempt=self.cursor,
            intervals=intervals_union([*self.spans, [self.started, self.started + elapsed]]),
            initialization=dict(self.initialization),
            chunk=self.chunk,
            sizes=dict(self.sizes),
            active_chunk=(activity or {}).get("batch_size"),
            recent=self.recent,
            threads=self.threads,
            hardware_changed=self.changed,
        )
        with file_lock(self.summary_lock):
            write_json(self.part / "progress.json", progress)
            parts = self._parts(self.started + elapsed)
            self.first_record = self.first_record or _get(self.first)
            merged, state, detail = _combine(parts, self.system["count"], self.first_record)
            cache_only = state in {"RUNNING", "PENDING"}
            manifest = None
            if self.snapshot is not None and not cache_only:
                try:
                    manifest = self.snapshot.read(self.root)
                except (ValueError, OSError):
                    if status != "FAILED":
                        raise
                    # Report the failure without following a changed output directory.
                    cache_only = True
            checkpoint(
                self.directory, merged, state, detail, activity=activity, cache_only=cache_only, manifest=manifest
            )
        return progress

    def _parts(self, instant):
        """Include concurrent active intervals up to this observation, never across a queue gap."""
        parts = []
        for i, (start, _) in enumerate(self.ranges):
            folder = self.directory / "parts" / str(i)
            if contains_symlink(folder / "progress.json"):
                raise ValueError("Unsafe shard checkpoint")
            item = cached_progress(folder)
            item.setdefault("next_attempt", start)
            if i != self.unit["part"] and item.get("status") == "RUNNING" and item.get("intervals"):
                lock = unit_lock(self.root, self.directory.name, {"part": i})
                if not contains_symlink(lock) and lock_is_held(lock, shared=True):
                    item["intervals"][-1][1] = max(item["intervals"][-1][1], instant)
                else:
                    item.update(status="STOPPED", reason="worker_exited")
            parts.append(item)
        return parts

    def elapsed_before(self):
        """Charge previous and overlapping activity once against a formula's time limit."""
        with file_lock(self.summary_lock):
            spans = [span for p in self._parts(self.started) for span in p.get("intervals", [])]
        return sum(max(0, min(end, self.started) - start) for start, end in intervals_union(spans))

    @property
    def ranges(self):
        from cryoxplorer.optimization.planning import split_attempts

        return split_attempts(self.system["count"], self.system["parts"])


def verify_allocation(root: Path, plan: dict, unit: dict) -> None:
    """Refuse mismatched scheduler leases, CPU masks or GPU types before any AP call."""
    width = max(unit["threads"], unit.get("startup_threads", 1))
    allowed = sorted(os.sched_getaffinity(0))
    if len(allowed) < width:
        raise ValueError("CPU affinity is smaller than the frozen allocation")
    if plan["slurm"]:
        if not os.environ.get("SLURM_ARRAY_JOB_ID") or int(os.environ.get("SLURM_CPUS_PER_TASK", "0")) != max(
            plan["min_cpus"], width
        ):
            raise ValueError("Expected a matching Slurm array allocation")
        if os.environ.get("SLURM_MEM_PER_NODE"):
            if int(os.environ["SLURM_MEM_PER_NODE"]) * (1 << 20) < plan["memory_per_worker"]:
                raise ValueError("Allocation has insufficient memory")
        os.sched_setaffinity(0, allowed[:width])
    if not plan["gpu_budget"]:
        return
    name = assigned_gpu(plan["gpu_type"])
    model = root / ".gpu-model.json"
    lock = root / ".locks" / "gpu-model.lock"
    if contains_symlink(model, lock):
        raise ValueError("Unsafe GPU identity record")
    with file_lock(lock):
        item = _get(model) or _publish_once(model, {"name": name, "requested": plan["gpu_type"]})
        if item["name"] != name:
            raise ValueError("GPU type changed within the experiment")
