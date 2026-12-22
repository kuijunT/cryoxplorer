"""Recheck the published automatic-computing tables without a model, cluster or client.

This independently verifies the exported data, not the unpublished RES and CELL files.
The original experiments verify those files before reducing them to these tables.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, median


def _read(root: Path, filename: str) -> list[dict]:
    with (root / filename).open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows or any(None in row or None in row.values() for row in rows):
        raise ValueError(f"Empty or malformed {filename}")
    return rows


def _validate_candidates(rows, cases, order):
    """Require a complete range per system and a matching result for every identical input."""
    seen = defaultdict(dict)
    reference = {}
    for item in rows:
        key = item["case"], item["task"]
        sha = item["input_sha256"]
        index = int(item["attempt"])
        value = float(item["enthalpy_eV_atom"])
        if not re.fullmatch("[0-9a-f]{64}", sha) or not math.isfinite(value):
            raise ValueError(f"Invalid scientific data at {key} #{index}")
        if index in seen[key] or item["status"] != "CONVERGED":
            raise ValueError(f"Duplicate or unconverged result at {key} #{index}")
        seen[key][index] = sha
        identity = (item["task"], int(item["atoms"]))
        previous, baseline = reference.setdefault(sha, (identity, value))
        if identity != previous or abs(baseline - value) > 1e-6:
            raise ValueError(f"Composition or enthalpy mismatch at {key} #{index}")
    if seen.keys() != cases.keys():
        raise ValueError("Candidate table does not cover exactly the reported experiments")
    for key, (n, size) in cases.items():
        if sorted(seen[key]) != list(range(1, n + 1)):
            raise ValueError(f"Missing or out-of-range candidate at {key}")
        if size:
            inputs = order[("small", "16", "64").index(size) : 30 : 3]
            if any(sha != inputs[(i - 1) % len(inputs)] for i, sha in seen[key].items()):
                raise ValueError(f"Frozen input order changed at {key}")
    return dict(count=len(rows), distinct_inputs=len(reference))


def _validate_endpoints(rows, order):
    """All values are absolute differences in eV, eV/Å, eV/Å³ and eV per atom."""
    columns = [k for k in rows[0] if k.startswith(("initial_", "final_"))] + ["abs_dH_eV_atom"]
    seen = defaultdict(set)
    for row in rows:
        case, key = row["case"], row["candidate"]
        if row["converged"] != "True" or key in seen[case]:
            raise ValueError(f"Duplicate or unconverged endpoint in {case}")
        seen[case].add(key)
        if key.startswith("sample-") and row["input_sha256"] != order[int(key[7:])]:
            raise ValueError(f"Changed input for {case}/{key}")
        for col in columns:
            if not 0 <= float(row[col]) <= (1e-6 if col == "abs_dH_eV_atom" else 1e-10):
                raise ValueError(f"Failed {col} comparison for {case}/{key}")
    for case, samples in seen.items():
        if case.endswith("/trial"):
            continue
        expected = [0, len(order) - 1] if case.startswith(("shutdown/", "shutdown-local/")) else range(len(order))
        if samples != {f"sample-{i:03d}" for i in expected}:
            raise ValueError(f"Missing validation samples for {case}")
    return dict(count=len(rows), maxima={k: max(float(row[k]) for row in rows) for k in columns})


def _timing(rows):
    groups = defaultdict(list)
    monitoring = defaultdict(dict)
    for row in rows:
        name = re.sub(r"-\d+$", "", row["case"])
        if not 0 < float(row["first_commit_s"]) <= float(row["wall_s"]):
            raise ValueError(f"Invalid response time in {name}")
        if "monitor-" in name:
            pair = re.sub(r"monitor-(on|off)", "monitor", row["case"])
            switch = "on" if "-on-" in row["case"] else "off"
            if (switch == "on") != (int(row["monitors"]) == int(row["workers"])):
                raise ValueError(f"Missing monitor evidence in {name}")
            monitoring[pair][switch] = float(row["wall_s"])
        else:
            groups[name].append(row)
    benchmark = {}
    for name, items in groups.items():
        wall = [float(r["wall_s"]) for r in items]
        benchmark[name] = dict(
            n=len(wall),
            mean_s=mean(wall),
            median_s=median(wall),
            range_s=[min(wall), max(wall)],
            first_median_s=median(float(r["first_commit_s"]) for r in items),
        )
    monitor = {}
    for label, sustained in (("10", False), ("40", True)):
        pairs = [r for key, r in monitoring.items() if key.startswith("sustained/") == sustained]
        monitor[label] = dict(
            pairs=len(pairs),
            ratio_of_means=mean(r["on"] for r in pairs) / mean(r["off"] for r in pairs),
            mean_of_ratios=mean(r["on"] / r["off"] for r in pairs),
        )
    return benchmark, monitor


def _accounting(rows):
    """Count every allocation once, including stopped trials and failed validations."""
    seen = set()
    core, gpu = 0, 0
    for row in rows:
        if row["job"] in seen or row["state"] in {"PENDING", "RUNNING", "COMPLETING"}:
            raise ValueError(f"Duplicate or unfinished job {row['job']}")
        seen.add(row["job"])
        seconds = int(row["allocated_s"])
        for unit, field in (("cpus", "core_h"), ("gpus", "gpu_h")):
            expected = seconds * int(row[unit]) / 3600
            if seconds < 0 or expected < 0 or not math.isclose(expected, float(row[field]), rel_tol=1e-9):
                raise ValueError(f"Invalid allocation for {row['job']}")
        core += seconds * int(row["cpus"])
        gpu += seconds * int(row["gpus"])
    return dict(core_h=core / 3600, gpu_h=gpu / 3600, states=dict(Counter(row["state"] for row in rows)))


def _stamp(text: str) -> float:
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise ValueError("Worker times must include a UTC offset")
    return value.timestamp()


def _direct_cost(rows):
    """Charge bound cores and any single local GPU separately from Slurm."""
    finished = {}
    seen = set()
    core = gpu = 0.0
    for row in sorted(rows, key=lambda r: _stamp(r["start_utc"])):
        start, end = _stamp(row["start_utc"]), _stamp(row["end_utc"])
        seconds = float(row["elapsed_s"])
        cpus, gpus = int(row["cpus"]), int(row["gpus"])
        mask = json.loads(row["affinity"])
        if (
            row["executor"] != "direct"
            or row["case"] in seen
            or gpus not in (0, 1)
            or not 1 <= cpus <= 4
            or not isinstance(mask, list)
            or any(type(cpu) is not int or cpu < 0 for cpu in mask)
            or len(set(mask)) != cpus
            or len(mask) != cpus
            or not 0 < seconds <= float(row["limit_s"])
            or not math.isclose(end - start, seconds, abs_tol=0.1)
            or not math.isclose(seconds * cpus / 3600, float(row["core_h"]))
            or not math.isclose(seconds * gpus / 3600, float(row["gpu_h"]))
        ):
            raise ValueError(f"Invalid direct measurement for {row['case']}")
        for resource in [*mask, "gpu"] if gpus else mask:
            key = (row["host"], resource)
            if start < finished.get(key, 0):
                raise ValueError("Direct measurements overlap on the same CPU or GPU")
            finished[key] = end
        seen.add(row["case"])
        core += cpus * seconds
        gpu += seconds * gpus
    return dict(count=len(rows), core_h=core / 3600, gpu_h=gpu / 3600)


def _worker_times(runs, intervals, batches):
    """Recompute active wall seconds and overlap from workers, excluding any queue gaps."""
    workers = defaultdict(lambda: defaultdict(list))
    for row in intervals:
        key = row["case"], row["task"]
        left, right = _stamp(row["start_utc"]), _stamp(row["end_utc"])
        spans = workers[key][int(row["part"])]
        if left >= right or any(left < b and a < right for a, b in spans):
            raise ValueError(f"Invalid or overlapping intervals on one worker in {key}")
        spans.append((left, right))
    if set(workers) != {(r["case"], r["task"]) for r in runs}:
        raise ValueError("Worker intervals do not cover the reported runs")
    for row in batches:
        key = row["case"], row["task"]
        end = _stamp(row["ap_end_utc"])
        start = end - float(row["seconds"])
        spans = workers.get(key, {}).get(int(row["part"]), ())
        if not any(a <= start < end <= b for a, b in spans):
            raise ValueError(f"AP ran outside its worker interval in {key}")
    overview = {}
    for row in runs:
        key = row["case"], row["task"]
        parts = workers[key]
        if set(parts) != set(range(int(row["parts"]))):
            raise ValueError(f"Missing worker in {key}")
        changes = Counter()
        for spans in parts.values():
            for left, right in spans:
                changes[left] += 1
                changes[right] -= 1
        active = 0
        union = excess = simultaneous = 0.0
        previous = min(changes)
        for instant in sorted(changes):
            seconds = instant - previous
            if active:
                union += seconds
                excess += (active - 1) * seconds
                if active > 1:
                    simultaneous += seconds
            active += changes[instant]
            previous = instant
        if not math.isclose(union, float(row["active_union_s"]), abs_tol=1e-4) or not math.isclose(
            excess, float(row["worker_sum_minus_union_s"]), abs_tol=1e-4
        ):
            raise ValueError(f"Worker time totals disagree in {key}")
        overview["/".join(key)] = dict(active_s=union, concurrent_s=simultaneous)
    return overview


def _gpu_windows(runs, intervals, batches):
    """Count full warm batches in a common allocation, charging gaps and final ingestion.

    These trials use one contiguous worker interval per GPU. Only report a
    two-card rate when two AP calls actually overlap, never for a queue gap.
    """
    windows = {}
    for run in runs:
        cards = int(run["cuda"])
        if not cards:
            continue
        label = run["case"] + "/" + run["task"]
        windows[label] = None

        def matches(row):
            return row["case"] == run["case"] and row["task"] == run["task"]

        spans = [r for r in intervals if matches(r)]
        if cards not in (1, 2) or int(run["parts"]) != cards or len(spans) != cards:
            continue
        left = max(_stamp(s["start_utc"]) for s in spans)
        right = min(_stamp(s["end_utc"]) for s in spans)
        calls = []
        for row in batches:
            if (
                not matches(row)
                or int(row["batch_size"]) != 10
                or row["warm"] != "True"
                or row["priority"] != "False"
                or row["reason"]
                or int(row["failures"])
            ):
                continue
            end = _stamp(row["ap_end_utc"])
            start = end - float(row["seconds"])
            saved = _stamp(row["finished_utc"])
            if not start < end <= saved:
                raise ValueError(f"Invalid GPU batch timestamps in {label}")
            if left <= start and saved <= right:
                calls.append((int(row["part"]), start, end, saved))
        if not calls:
            continue
        if cards == 2 and not any(a != b and max(x, u) < min(y, v) for a, x, y, _ in calls for b, u, v, _ in calls):
            continue
        elapsed = max(r[3] for r in calls) - min(r[1] for r in calls)
        samples = len(calls) * 10
        windows[label] = dict(
            model=run["gpu_model"], cards=cards, samples=samples, seconds=elapsed, per_hour=samples * 3600 / elapsed
        )
    return windows


def summarize(root: Path):
    """Validate the released benchmark set and return reproducible machine-readable statistics."""
    timings = _read(root, "results.csv")
    order = json.loads((root / "environment.json").read_text())["input_order"]
    cases = {}
    runs = _read(root, "runs.csv")
    for table, field in ((timings, "attempts"), (runs, "n")):
        for row in table:
            key = row["case"], row.get("task", "Si")
            if key in cases or int(row[field]) != int(row["converged"]):
                raise ValueError(f"Unexpected or duplicate result at {key}")
            cases[key] = int(row[field]), row.get("size")
    candidates = _validate_candidates(_read(root, "candidates.csv"), cases, order)
    endpoints = _validate_endpoints(_read(root, "validation.csv"), order)
    benchmark, monitor = _timing(timings)
    jobs = _accounting(_read(root, "slurm-accounting.csv"))
    spans, batches = _read(root, "worker-intervals.csv"), _read(root, "batches.csv")
    workers = _worker_times(runs, spans, batches)
    for trial in _read(root, "calibration.csv"):
        if not 0 <= float(trial["trial_elapsed_s"]) <= float(trial["budget_s"]):
            raise ValueError(f"Calibration exceeded budget for {trial['case']}")
    delays = defaultdict(list)
    per_job = defaultdict(lambda: defaultdict(list))
    for entry in _read(root, "availability.csv"):
        committed, verified, indexed = (
            datetime.fromisoformat(entry[k + "_utc"]) for k in ("committed", "verified", "indexed")
        )
        if not committed <= verified <= indexed:
            raise ValueError("Invalid candidate availability timestamps")
        elapsed = (indexed - committed).total_seconds()
        if not math.isclose(elapsed, float(entry["sync_s"]), abs_tol=1e-6):
            raise ValueError("Sync delay does not match reported timestamps")
        per_job[entry["job"]][entry["sync"]].append(elapsed)
        delays[entry["sync"]].append(elapsed)
    return dict(
        jobs=jobs,
        direct=_direct_cost(_read(root, "direct-accounting.csv")),
        workers=workers,
        gpu_windows=_gpu_windows(runs, spans, batches),
        candidates=candidates,
        endpoints=endpoints,
        monitor=monitor,
        timing=benchmark,
        sync_median_s={k: median(v) for k, v in delays.items()},
        paired_sync_median_s={
            job: {k: median(v) for k, v in values.items()} for job, values in per_job.items() if len(values) > 1
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    print(json.dumps(summarize(parser.parse_args().report), indent=2, allow_nan=False, sort_keys=True))
