"""Interval-aware experiment resource reports and bounded time-weighted chart data."""

import csv
import io
import json
import math
from collections import defaultdict
from datetime import UTC, datetime
from heapq import merge

METRICS = ("cpu", "rss", "sm", "vram")


def _union(intervals):
    """Count parallel wall-clock intervals once. Do not include gaps between launches."""
    seconds = 0
    end = 0
    for start, stop in sorted(intervals):
        seconds += max(0, stop - max(start, end))
        end = max(end, stop)
    return seconds


def _sum(values):
    values = list(values)
    return sum(values) if values and None not in values else None


def _slots(point):
    if "slots" in point:
        for offset, dt, rss, sm, vram in point["slots"]:
            yield point["time"] + offset, dt, (point["cpu"], rss, sm, vram)
    else:
        yield point["time"], point["dt"], tuple(point[key] for key in METRICS)


def _intervals(item):
    """Yield measured intervals in sample order, including sub-minute observations."""
    for point in item["points"]:
        for start, dt, values in _slots(point):
            if dt > 0:
                if not item["summary"]["uses_gpu"]:
                    values = (values[0], values[1], None, None)
                yield start, start + dt, values


def _events(index, item):
    """End the previous observation before opening the next one at a shared boundary."""
    for start, end, values in _intervals(item):
        left, right = round(start, 5), round(end, 5)
        if right > left:
            yield left, 1, index, values
            yield right, 0, index, ()


def segments(items):
    """Merge ordered streams with one pending event per worker, even on long runs."""
    if len(items) == 1:
        yield from _intervals(items[0])
        return
    active = {}
    previous = 0
    events = [_events(i, item) for i, item in enumerate(items)]
    for stamp, opening, index, values in merge(*events):
        if active and stamp > previous:
            gpu = [v for k, v in active.items() if items[k]["summary"]["uses_gpu"]]
            yield (
                previous,
                stamp,
                (
                    _sum(v[0] for v in active.values()),
                    _sum(v[1] for v in active.values()),
                    max((v[2] for v in gpu if v[2] is not None), default=None),
                    _sum(v[3] for v in gpu),
                ),
            )
        if opening:
            active[index] = values
        else:
            active.pop(index, None)
        previous = stamp


def sample_totals(intervals):
    """Return additive coverage and SM integral, then simultaneous RSS and VRAM peaks."""
    sampled = gpu_seconds = sm_integral = 0.0
    peak_rss = peak_vram = None
    for left, right, (_, rss, sm, vram) in intervals:
        if rss is not None:
            sampled += right - left
            peak_rss = max(peak_rss or 0, rss)
        if sm is not None:
            gpu_seconds += right - left
            sm_integral += (right - left) * sm
        if vram is not None:
            peak_vram = max(peak_vram or 0, vram)
    return sampled, gpu_seconds, sm_integral, peak_rss, peak_vram


def _chart(segments, window, end):
    """Return at most 600 evenly spaced points. Missing samples stay null."""
    if not segments:
        return []
    start = max(segments[0][0], end - window) if window else segments[0][0]
    if end <= start:
        return []
    step = 5 * max(1, math.ceil((end - start) / (599 * 5)))
    first = math.floor(start / step) * step
    buckets = []
    for index in range(min(600, math.ceil((end - first) / step))):
        buckets.append(([0.0] * 4, [0.0] * 4))
    for left, right, values in segments:
        left, right = max(start, left), min(right, end)
        while left < right:
            index = int((left - first) // step)
            if index >= len(buckets):
                break
            sums, weights = buckets[index]
            boundary = min(first + (index + 1) * step, right)
            if boundary <= left:
                break
            for j, value in enumerate(values):
                if value is not None:
                    sums[j] += value * (boundary - left)
                    weights[j] += boundary - left
            left = boundary
    points = []
    for i, (sums, weights) in enumerate(buckets):
        point = {"time": min(end, first + (i + 1) * step), "seconds": max(weights)}
        for j, name in enumerate(METRICS):
            point[name] = sums[j] / weights[j] if weights[j] else None
        points.append(point)
    return points


def _allocation(states, jobs, slurm):
    """Use allocation time from sacct. Direct CPU slots count only on bound workers."""
    if slurm:
        billed = [job for job in jobs if job["start"] is not None and job["seconds"] is not None]
        cpu = _sum(job["cpus"] * job["seconds"] if job["cpus"] is not None else None for job in billed)
        gpu = _sum(job["gpus"] * job["seconds"] if job["gpus"] is not None else None for job in billed)
    else:
        cpu = _sum(
            state["cpus"] * (state["through"] - state["start"]) if state.get("cpus") else None for state in states
        )
        gpu = None
    return cpu, gpu


def _pause(states, resumes, queue):
    """Count only breaks after a stopped instance. Other systems may already be done."""
    intervals = [(state["start"], state["through"]) for state in states]
    periods = []
    for stamp in resumes:
        latest = {
            (state["index"], state.get("part", 0)): state
            for state in sorted(states, key=lambda s: s["through"])
            if state["through"] < stamp and state["end"] is not None
        }
        previous = max(
            (s["through"] for s in latest.values() if s["status"] != "DONE"),
            default=None,
        )
        if previous is not None:
            periods.append((previous, stamp))
    occupied = [*intervals, *queue]
    return max(0, _union([*periods, *occupied]) - _union(occupied)) if intervals else None


def _latest(items):
    """A new holder of a task lock supersedes any unclosed previous worker."""
    latest = {}
    for item in items:
        state = item["summary"]
        index = (state["index"], state.get("part", 0))
        if index not in latest or state["start"] > latest[index]["summary"]["start"]:
            latest[index] = item
    return latest


def _live(items, now):
    """Use only fresh running instances. Never present a finished sample as current."""
    active = [item for item in _latest(items).values() if item["summary"]["end"] is None]
    recent = [
        item
        for item in active
        if item["points"]
        and item["points"][-1]["seq"] == item["summary"].get("seq", item["points"][-1]["seq"])
        and now - item["summary"]["through"] < 16
    ]
    current = [item["points"][-1] for item in recent]
    gpu = [item["points"][-1] for item in recent if item["summary"]["uses_gpu"]]
    if len(gpu) != sum(item["summary"]["uses_gpu"] for item in active):
        gpu = []
    return {
        "cpu": _sum(p["cpu"] for p in current) if len(recent) == len(active) else None,
        "rss": _sum(p["rss"] for p in current) if len(recent) == len(active) else None,
        "sm": max((p["sm"] for p in gpu if p["sm"] is not None), default=None),
        "vram": _sum(p["vram"] for p in gpu),
        "cpus": _sum(item["summary"].get("cpus") for item in active),
        "stale": len(active) != len(recent),
    }


def _missing_allocations(states, jobs):
    """sacct can lag the worker timeline, particularly just after resume."""
    billed = {j["job"] for j in jobs if j["start"] is not None and j["seconds"] is not None}
    return any(s.get("job") and s["job"] not in billed for s in states)


def _summary(items, jobs, tasks, intervals_sampled, page, slurm, scope):
    states = [item["summary"] for item in items]
    intervals = [(state["start"], state["through"]) for state in states]
    now = page["timestamp"]
    running = any(row.get("status") in ("RUNNING", "PENDING", "UNKNOWN") for row in tasks)
    queue = []
    for job in jobs:
        if job["submit"] is not None:
            until = now if job["state"] == "PENDING" else job["start"] or job["end"]
            if until is not None and until >= job["submit"]:
                queue.append((job["submit"], until))
    observed = _sum(state["cpu_seconds"] for state in states)
    incomplete = any(state.get("cpu_incomplete") for state in states)
    used = None if incomplete else observed
    accounting = _sum(job["cpu_seconds"] for job in jobs if job["start"] is not None)
    actual = _union(intervals) if intervals else None
    cumulative = sum(stop - start for start, stop in intervals) if intervals else None
    source = "worker" if states else "missing"
    if not states:
        # A historical AP timer measures only the calculation, not a whole process tree.
        cumulative = _sum(row.get("wall_seconds") for row in tasks)
        used = _sum(row.get("cpu_seconds") for row in tasks)
        if used is not None or cumulative is not None:
            source = "ap"
            actual = cumulative if len(tasks) == 1 else None
        elif accounting is not None:
            source = "slurm"
            used = accounting
            intervals = [(j["start"], j["end"]) for j in jobs if j["start"] is not None and j["end"] is not None]
            actual = _union(intervals) if intervals else None
            cumulative = _sum(j["seconds"] for j in jobs if j["start"] is not None)
    missing = slurm and _missing_allocations(states, jobs)
    if missing:
        accounting = allocated = cards = None
    else:
        allocated, cards = _allocation(states, jobs, slurm)
    attempted = _sum(row.get("attempted") for row in tasks)
    measured = page.get("totals", {}).get(scope)
    sampled, gpu_seconds, integral, peak_rss, peak_vram = measured or sample_totals(intervals_sampled)
    sm = integral / gpu_seconds if gpu_seconds else None
    last = max((right for left, right in intervals), default=None)
    return {
        "source": source,
        "start": min((a for a, b in intervals), default=None),
        "end": last if not running and all(s["end"] is not None for s in states) else None,
        "through": last,
        "elapsed": actual,
        "cumulative": cumulative,
        "queue": _union(queue) if queue and not missing else None,
        "paused": None if missing else _pause(states, page["resumes"], queue),
        "suspended": None if missing else _sum(j["suspended"] for j in jobs),
        "cpu_hours": used / 3600 if used is not None else None,
        "cpu_hours_lower_bound": observed / 3600 if incomplete and observed is not None else None,
        "slurm_cpu_hours": accounting / 3600 if accounting is not None else None,
        "allocated_hours": allocated / 3600 if allocated is not None else None,
        "efficiency": 100 * used / allocated if used is not None and allocated and source != "ap" else None,
        "gpu_hours": cards / 3600 if cards is not None else None,
        "gpu_average": sm,
        "gpu_seconds": gpu_seconds,
        "sampled": sampled,
        "peak_rss": peak_rss,
        "peak_vram": peak_vram,
        "attempted": attempted,
        "converged": _sum(row.get("converged") for row in tasks),
        "throughput": attempted * 3600 / actual if actual and attempted is not None else None,
        "nodes": sorted({s["node"] for s in states} | {j["node"] for j in jobs if j["node"]}),
        "gpu_names": sorted({name for s in states for name in s.get("gpu_names", [])}),
        "instances": len(states),
        "uses_gpu": any(s["uses_gpu"] for s in states),
        "current": _live(items, now),
    }


def report(entry, page, task=None, window=300):
    """Separate experiment totals, per-system summaries and the selected chart scope."""
    if task is not None and task not in entry["systems"]:
        raise ValueError("Unknown experiment task")
    if window not in {0, 300, 1800, 3600}:
        raise ValueError("Choose 300, 1800, 3600 seconds or 0 for the full timeline")
    budget = entry.get("resources") or {}
    if "concurrent" not in budget:
        budget = {}
    slurm = (entry["environment"] == "demo" and not budget) or (entry.get("settings") or {}).get("slurm") is not None
    state = entry.get("state") or {}
    if budget.get("automatic") and state.get("calibration_cost"):
        budget = {**budget, "calibration_cost": state["calibration_cost"]}
    tasks = state.get("tasks", [])
    grouped = defaultdict(list)
    jobs = defaultdict(list)
    for item in page["items"]:
        grouped[item["summary"]["index"]].append(item)
    for job in page["jobs"]:
        jobs[job["index"]].append(job)
    details = []
    selected = None
    for index, name in enumerate(entry["systems"]):
        intervals = list(segments(grouped[index])) if task == name or "totals" not in page else []
        row = _summary(grouped[index], jobs[index], tasks[index : index + 1], intervals, page, slurm, index)
        status = tasks[index]["status"] if index < len(tasks) else "UNKNOWN"
        hardware = [
            {
                "node": item["summary"]["node"],
                "job": item["summary"].get("job"),
                "gpus": item["summary"].get("gpu_names", []),
                **item["summary"]["hardware"],
            }
            for item in grouped[index]
            if item["summary"].get("hardware")
        ]
        details.append(
            {
                **row,
                "task": name,
                "status": status,
                "jobs": jobs[index],
                "hardware": hardware,
                "performance": tasks[index].get("performance") if index < len(tasks) else None,
            }
        )
        if task == name:
            selected = intervals
    all_segments = page["combined"] if "combined" in page else list(segments(page["items"]))
    total = _summary(page["items"], page["jobs"], tasks, all_segments, page, slurm, -1)
    series = all_segments if selected is None else selected
    scope = total if task is None else details[entry["systems"].index(task)]
    end = scope["through"] or page["timestamp"]
    warnings = set(page["warnings"])
    if total["cpu_hours_lower_bound"] is not None:
        warnings.add("cpu_incomplete")
    if slurm and _missing_allocations((item["summary"] for item in page["items"]), page["jobs"]):
        warnings.add("accounting_unavailable")
    missing = [row for row in details if not row["instances"] and row["status"] not in ("PENDING", "UNKNOWN")]
    if any(row["source"] in {"ap", "missing"} for row in missing) or (missing and page["items"]):
        warnings.add("partial")
    if missing and page["items"]:
        # Do not divide attempts or allocations for all systems by partial observations.
        total.update(throughput=None, efficiency=None)
    latest = _latest(page["items"])
    interrupted = set()
    for item in page["items"]:
        state = item["summary"]
        index = state["index"]
        closed = item is not latest[index, state.get("part", 0)] or details[index]["status"] in {
            "DONE",
            "STOPPED",
            "FAILED",
        }
        if state["status"] == "INTERRUPTED" or (state["end"] is None and closed):
            interrupted.add(index)
    if interrupted:
        warnings.add("interrupted")
        for index in interrupted:
            details[index].update(throughput=None, efficiency=None)
        total.update(throughput=None, efficiency=None)
    if total["current"]["stale"]:
        warnings.add("stale")
    if not page.get("more") and any(
        row["source"] == "worker" and row["elapsed"] and row["sampled"] < row["elapsed"] - 0.1
        for row in [total, *details]
    ):
        warnings.add("gaps")
    if page.get("more"):
        warnings.add("syncing")
        total.update(throughput=None, efficiency=None)
    return {
        "id": entry["id"],
        "task": task,
        "budget": budget or None,
        "first_available": (entry.get("state") or {}).get("first_available"),
        "total": total,
        "tasks": details,
        "series": _chart(series, window, end),
        "warnings": sorted(warnings),
        "synced": page.get("synced"),
        "offline": page.get("offline", False),
        "demo": entry["environment"] == "demo",
        "slurm": slurm,
    }


def csv_report(result):
    """Generate UTF-8 CSV with explicit units and escaped spreadsheet formula prefixes."""
    if "syncing" in result["warnings"]:
        raise ValueError("Wait for resource synchronization to finish before exporting")
    fields = [
        "task",
        "source",
        "start",
        "end",
        "elapsed",
        "cumulative",
        "queue",
        "paused",
        "suspended",
        "cpu_hours",
        "slurm_cpu_hours",
        "allocated_hours",
        "efficiency",
        "gpu_hours",
        "gpu_average",
        "gpu_seconds",
        "sampled",
        "peak_rss",
        "peak_vram",
        "attempted",
        "converged",
        "throughput",
        "nodes",
        "instances",
    ]
    # Budget columns describe a request once, independent of reconnects and worker instances.
    budget = result.get("budget") or {}
    columns = {
        "workers": "configured_workers",
        "concurrent": "max_concurrent_tasks",
        "threads": "threads_per_task",
        "cpu_budget": "user_cpu_limit",
        "cpus_per_task": "requested_cpus_per_task",
        "gpus_per_task": "requested_gpus_per_task",
        "uses_cuda": "requires_cuda",
    }
    requested = [budget.get(key) if type(budget.get(key)) in (int, bool) else None for key in columns]
    for key in ("threads", "cpus_per_task", "gpus_per_task"):
        per_task, tasks = budget.get(key), budget.get("concurrent")
        peak = per_task * tasks if type(per_task) is int and type(tasks) is int else None
        if budget.get("automatic") and peak is not None:
            peak = min(peak, budget["gpu_budget" if key == "gpus_per_task" else "cpu_budget"])
        requested.append(peak)
    automatic = (
        [
            "automatic",
            "calibration_seconds",
            "calibration_queue_s",
            "calibration_core_hours",
            "calibration_gpu_hours",
            "first_committed_utc",
            "first_indexed_utc",
            "worker_parts",
            "active_workers",
            "steady_converged_per_hour",
            "estimated_remaining_s",
            "jit_builds",
            "jit_hits",
            "model_builds",
            "model_hits",
            "jit_wait_s",
            "calibration_billing_pending",
            "first_verified_utc",
            "first_verified_s",
            "warm_samples_by_atoms_json",
            "mixed_or_unknown_attempts",
        ]
        if budget.get("automatic")
        else []
    )
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(
        [
            "experiment",
            "simulated",
            "scope",
            "source",
            "start_utc",
            "end_utc",
            "elapsed_s",
            "task_total_s",
            "queue_s",
            "pause_s",
            "slurm_suspended_task_s",
            "cpu_core_hours",
            "slurm_total_cpu_hours",
            "allocated_core_hours",
            "cpu_efficiency_pct",
            "allocated_gpu_hours",
            "busiest_process_sm_pct",
            "gpu_sampled_s",
            "rss_sampled_s",
            "peak_rss_bytes",
            "peak_vram_bytes",
            "attempted",
            "converged",
            "attempts_per_hour",
            "nodes",
            "instances",
            "warnings",
            "synced_utc",
            "offline",
            *columns.values(),
            "concurrent_cpu_budget",
            "peak_requested_cpus",
            "peak_requested_gpus",
            "cpu_core_hours_lower_bound",
            *automatic,
        ]
    )
    synced = datetime.fromtimestamp(result["synced"], UTC).isoformat() if result.get("synced") is not None else ""

    def spreadsheet_safe(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    for index, row in enumerate([{"task": "ALL", **result["total"]}, *result["tasks"]]):
        # Calibration and the first result belong to the experiment, not to
        # every formula. Repeating either produces misleading spreadsheet sums.
        cost = (budget.get("calibration_cost") or {}) if index == 0 else {}
        first = (result.get("first_available") or {}) if index == 0 else {}
        values = []
        for key in fields:
            value = row[key]
            if key in ("start", "end") and value is not None:
                value = datetime.fromtimestamp(value, UTC).isoformat()
            if isinstance(value, list):
                value = ", ".join(value)
            values.append(spreadsheet_safe(value))
        performance = row.get("performance") or {}
        init = performance.get("initialization", {})
        measurements = (
            [
                True,
                cost.get("elapsed"),
                cost.get("queue_seconds"),
                cost.get("allocated_cpu_hours", cost.get("cpu_hours")),
                cost.get("allocated_gpu_hours", cost.get("gpu_hours")),
                first.get("committed"),
                first.get("indexed"),
                performance.get("parts"),
                performance.get("active"),
                performance.get("steady_hour"),
                performance.get("remaining_s"),
                *[
                    init.get(key, 0) if init else None
                    for key in ("jit_built", "jit_cached", "model_built", "model_hit")
                ],
                init.get("jit_wait_seconds"),
                cost.get("billing_pending"),
                first.get("verified"),
                first.get("seconds"),
                json.dumps(performance["by_atoms"], allow_nan=False, separators=(",", ":"))
                if performance.get("by_atoms")
                else None,
                performance.get("mixed_attempts"),
            ]
            if automatic
            else []
        )
        writer.writerow(
            [
                result["id"],
                result["demo"],
                *values,
                ",".join(result["warnings"]),
                synced,
                result["offline"],
                *requested,
                row.get("cpu_hours_lower_bound"),
                *map(spreadsheet_safe, measurements),
            ]
        )
    return stream.getvalue().encode("utf-8-sig")
