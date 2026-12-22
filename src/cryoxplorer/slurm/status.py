"""Observe scheduler jobs without equating job completion with a search target."""

import json
import time
from collections import defaultdict
from pathlib import Path

from cryoxplorer.identity import execution_ids, identity_field
from cryoxplorer.locking import lock_is_held
from cryoxplorer.optimization.planning import unit_lock, units_for
from cryoxplorer.paths import contains_symlink
from cryoxplorer.records import cached_progress, read_run
from cryoxplorer.slurm.scheduler import query_jobs


def _systems(root, formulas, rows):
    """Keep one UI row per system while exposing all underlying scheduler IDs."""
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["formula"]].append(row)
    result = []
    for index, name in enumerate(formulas):
        parts = grouped[name]
        current = cached_progress(root / name)
        by_state = {part["status"]: part for part in parts}
        first = next(
            by_state[s] for s in ("RUNNING", "UNKNOWN", "PENDING", "FAILED", "STOPPED", "DONE") if s in by_state
        )
        current.update(index=index, formula=name, status=first["status"], reason=first.get("reason", ""))
        if first.get("display_status"):
            current["display_status"] = first["display_status"]
        ids = [p["job_id"] for p in parts if p.get("job_id")]
        if ids:
            current.update(
                job_ids=ids, job_id=first.get("job_id", ids[0]), scheduler_state=first.get("scheduler_state")
            )
        if "performance" in current:
            current["performance"]["active"] = sum(p["status"] == "RUNNING" for p in parts)
        if current["status"] == "DONE" and current["attempted"] != sum(p["attempted"] for p in parts):
            current.update(status="STOPPED", reason="incomplete_summary")
        result.append(current)
    return result


def status(root: Path, *, squeue="squeue", sacct="sacct", scheduler_cache=None, per_unit=False) -> dict:
    record = read_run(root)
    submissions = sorted(
        (json.loads(p.read_text()) for p in (root / "submissions").glob("*.json")), key=lambda item: item["sequence"]
    )
    ids = tuple(row["job_id"] for row in submissions)
    current = time.monotonic()
    if (
        scheduler_cache is not None
        and scheduler_cache.get("ids") == ids
        and current - scheduler_cache["queried_at"] < 10
    ):
        jobs = scheduler_cache["jobs"]
    else:
        if scheduler_cache is not None and scheduler_cache.get("accounting_user"):
            jobs = query_jobs(ids, squeue, sacct, accounting_user=scheduler_cache["accounting_user"])
        else:
            jobs = query_jobs(ids, squeue, sacct)
        if scheduler_cache is not None:
            scheduler_cache.update(ids=ids, queried_at=current, jobs=jobs)
    latest = {}
    unresolved = False
    for submission in submissions:
        for index in submission["indices"]:
            latest[index] = submission
            # The displayed task only references the latest submission. Keep the
            # lifecycle check aware of missing slots in earlier arrays as well.
            slot = f"{submission['job_id']}_{index - submission['offset']}"
            if slot not in jobs.states:
                unresolved = True
    rows = []
    spec = record["spec"]
    formulas = execution_ids(spec)
    for index, unit in enumerate(units_for(spec)):
        formula = formulas[unit["system"]]
        directory = root / formula
        lock = unit_lock(root, formula, unit)
        if "part" in unit:
            directory = directory / "parts" / str(unit["part"])
            if contains_symlink(directory / "progress.json", lock):
                raise ValueError("Unsafe automatic worker paths")
        row = {**cached_progress(directory), "index": index, identity_field(spec): formula}
        cached_status = row["status"]
        # Workers hold exclusive locks. A shared probe works with read-only handles on NFS too.
        held = lock_is_held(lock, shared=True)
        unresolved |= held
        submission = latest.get(index)
        if submission is not None:
            job_id = f"{submission['job_id']}_{index - submission['offset']}"
            observed = jobs.states.get(job_id) or jobs.states.get(submission["job_id"])
            row.update(job_id=job_id, scheduler_state=observed)
            if row["status"] != "DONE":
                if held:
                    row["status"] = "RUNNING"
                elif observed in {
                    "PENDING",
                    "CONFIGURING",
                    "RUNNING",
                    "COMPLETING",
                    "SUSPENDED",
                    "REQUEUED",
                    "REQUEUE_HOLD",
                    "RESIZING",
                }:
                    # These jobs still belong to the scheduler. A paused or requeued
                    # worker can temporarily have no visible lock on this node.
                    row["status"] = "PENDING" if observed != "RUNNING" else "RUNNING"
                elif observed is None:
                    row["status"] = "UNKNOWN"
                elif row["status"] in {"PENDING", "RUNNING"}:
                    row.update(status="STOPPED", reason=f"scheduler_{observed.lower()}")
        elif held and "part" in unit:
            row["status"] = "RUNNING"
        elif row["status"] == "RUNNING" and not held:
            row.update(status="STOPPED", reason="worker_not_running")
        if not held and cached_status in {"FAILED", "STOPPED"} and row["status"] != cached_status:
            # UI hint only: preserve the scheduler status used to guard against duplicate submission.
            row["display_status"] = cached_status
        rows.append(row)
    if scheduler_cache is not None:
        scheduler_cache["unresolved"] = unresolved
    if "optimization" in spec and not per_unit:
        rows = _systems(root, formulas, rows)
    return {"run_id": record["run_id"], "tasks": rows, "scheduler_errors": list(jobs.errors)}
