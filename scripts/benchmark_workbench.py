"""Time the real SQLite indexing and interactive queries on synthetic committed metadata."""

import argparse
import json
import math
import platform
import statistics
import tempfile
from pathlib import Path
from time import perf_counter

from cryox_client.cache import Index


def benchmark(directory: Path) -> dict:
    """Use 100 independent systems of 1,000 candidates each. No scientific file I/O."""
    index = Index(directory / "results.sqlite3")
    uid = "a" * 32
    index.register("benchmark", {"id": uid, "config_hash": "synthetic"})
    start = perf_counter()
    for task_id in range(100):
        task = f"system-{task_id}"
        rows = [
            {
                "task": task,
                "composition": "Si",
                "attempt": i,
                "candidate": f"Si-{i}",
                "status": "NONCONVERGED" if i % 5 == 0 else "CONVERGED",
                "enthalpy": -5 + ((i * 31) % 1000) / 10000,
                "atoms": 8,
                "committed": "2026-12-01T00:00:00Z",
                "checksum": "a" * 64,
                "trajectory": False,
                "initial": True,
                "result": True,
            }
            for i in range(1, 1001)
        ]
        for offset in (0, 500):
            index.insert(uid, {"rows": rows[offset : offset + 500], "cursor": {}, "more": task_id != 99})
    elapsed = perf_counter() - start
    start = perf_counter()
    groups = index.summary(uid)
    summary = perf_counter() - start
    if len(groups) != 100 or any(g["converged"] != 800 for g in groups):
        raise RuntimeError("Incorrect benchmark summary")
    times = []
    for task_id in range(100):
        start = perf_counter()
        result = index.results(uid, f"system-{task_id}", "Si", top_n=500, window=50, offset=100)
        if len(result["rows"]) != 100 or any(row["delta"] > 50 for row in result["rows"]):
            raise RuntimeError("Incorrect benchmark page")
        times.append(perf_counter() - start)
    return {
        "system": platform.platform(),
        "python": platform.python_version(),
        "candidates": 100000,
        "index_s": elapsed,
        "summary_s": summary,
        "median_page_s": statistics.median(times),
        "slowest_page_s": max(times),
        "sqlite_bytes": index.path.stat().st_size,
    }


def benchmark_resources(directory: Path, hours: int) -> dict:
    """Time a cold sync and three warm queries for 100 concurrent synthetic CPU tasks."""
    from cryox_client import usage
    from cryox_client.cache import resources

    from cryoxplorer.agent.sampler import minute

    if hours < 1:
        raise ValueError("Use at least one hour of samples")
    index = Index(directory / "resources.sqlite3")
    uid = "b" * 32
    systems = [f"system-{i}" for i in range(100)]
    entry = dict(id=uid, systems=systems, imported=False, settings={})
    index.register("benchmark", entry)
    tasks = [dict(formula=key, status="DONE", attempted=1000, converged=700) for key in systems]
    index.status(uid, dict(status="DONE", tasks=tasks))
    entry = index.entry(uid)
    start = 1760601600
    seconds = 3600 * hours
    before = perf_counter()
    for i, name in enumerate(systems):
        points = []
        for offset in range(0, seconds, 60):
            block = [
                {
                    "seq": t // 5 + 1,
                    "time": start + t,
                    "dt": 5,
                    "cpu": 1,
                    "rss": int(1e9 + 400 * i + 2**18 * math.sin(t * 0.1)),
                    "sm": None,
                    "vram": None,
                }
                for t in range(offset, offset + 60, 5)
            ]
            if offset + 60 <= seconds - 1800:
                points.append(minute(block))
            else:
                points.extend(block)
        summary = dict(
            experiment=uid,
            task=name,
            instance=f"{i:032x}",
            index=i,
            uses_gpu=False,
            node="simulated",
            start=start,
            through=start + seconds,
            end=start + seconds,
            status="DONE",
            seq=seconds // 5,
            sealed=(seconds - 1800) // 5,
            archive_bytes=1,
            cpus=1,
            sampled=seconds,
            cpu_seconds=seconds,
        )
        item = dict(summary=summary, points=points, cursor={"seq": seconds // 5, "archive": 1, "status": "DONE"})
        resources.insert(index, entry, dict(items=[item], jobs=[], resumes=[], warnings=[], more=False))
    inserted = perf_counter()
    resources.read(index, uid, scope=resources.ALL_TASKS, window=300)
    ready = perf_counter()
    timings = {}
    for key, task, window in (("recent", None, 300), ("one_system", systems[-1], 0), ("all", None, 0)):
        scope = systems.index(task) if task else resources.ALL_TASKS
        begin = perf_counter()
        page = resources.read(index, uid, scope=scope, window=window)
        result = usage.report(entry, page, task, window)
        timings[key] = perf_counter() - begin
        total = result["total"]
        if (
            total["elapsed"] != seconds
            or total["cpu_hours"] != len(tasks) * hours
            or not 0 < len(result["series"]) <= 600
        ):
            raise RuntimeError("Resource time or series validation failed")
    return {
        "system": platform.platform(),
        "python": platform.python_version(),
        "hours": hours,
        "observations": len(tasks) * seconds // 5,
        "simulate_and_insert_s": inserted - before,
        "initial_merge_s": ready - inserted,
        "queries_s": timings,
        "sqlite_bytes": index.path.stat().st_size,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, help="Test the filesystem hosting this directory")
    parser.add_argument("--resource-hours", type=int, help="Benchmark worker history instead of candidate records")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=args.parent) as tmp:
        test = (
            benchmark(Path(tmp)) if args.resource_hours is None else benchmark_resources(Path(tmp), args.resource_hours)
        )
        print(json.dumps(test, indent=2))
