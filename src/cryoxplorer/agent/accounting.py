"""Reconcile only this run's Slurm array tasks with scheduler accounting."""

import json
import re
from datetime import datetime
from pathlib import Path

from cryoxplorer.agent.resources import check_files
from cryoxplorer.paths import contains_symlink
from cryoxplorer.slurm.scheduler import ACCOUNTING_FIELDS
from cryoxplorer.store import read_run


def submissions(root: Path, uid: str, *, per_unit=False):
    """Map the array identity reported by Slurm back to the frozen system index."""
    folder = root / "submissions"
    if contains_symlink(folder):
        raise ValueError("Unsafe scheduler directory")
    jobs = {}
    plan = None
    if not per_unit and (root / "run.json").exists():
        plan = read_run(root)["spec"].get("optimization")
    for path in folder.glob("*.json"):
        check_files(path)
        item = json.loads(path.read_text())
        job, offset, command = item["job_id"], item["offset"], item["command"]
        if (
            not re.fullmatch("[0-9]+", job)
            or f"--job-name=cryox-{uid[:8]}" not in command
            or command[-3:] != [str(root / "worker.sbatch"), str(root), str(offset)]
            or type(offset) is not int
            or offset < 0
        ):
            raise ValueError("Submission identity mismatch")
        for index in item["indices"]:
            if type(index) is not int or index < offset:
                raise ValueError("Invalid array index")
            if plan and index >= len(plan["units"]):
                raise ValueError("Unknown worker index in submission")
            jobs[f"{job}_{index - offset}"] = plan["units"][index]["system"] if plan else index
    return jobs


def _seconds(value):
    days, _, clock = value.rpartition("-")
    fields = clock.split(":")
    if not re.fullmatch(r"(?:\d+-)?\d+:\d+(?::\d+)?(?:\.\d+)?", value):
        return None
    return int(days or 0) * 86400 + sum(float(field) * 60**i for i, field in enumerate(reversed(fields)))


def _stamp(value):
    try:
        return datetime.fromisoformat(value).timestamp()
    except ValueError:
        return None


def _size(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([KMGT]?)", value)
    if not match:
        return None
    return int(float(match[1]) * 1024 ** (" KMGT".index(match[2]) if match[2] else 0))


def parse(output, jobs, title, user):
    """Use array-level allocation and TotalCPU once. Only .batch supplies step MaxRSS."""
    rows = {}
    peaks = {}
    for line in output.splitlines():
        parts = line.strip().split("|")
        if len(parts) != len(ACCOUNTING_FIELDS.split(",")):
            continue
        job, state, name, owner, elapsed, used, resources, submit, start, end, host, suspended, rss = parts
        parent, _, step = job.partition(".")
        if parent not in jobs:
            continue
        if step == "batch":
            peaks[parent] = _size(rss)
        if step or owner != user or name != title or not state:
            continue
        counts = dict(re.findall(r"(?:^|,)(cpu|gres/gpu)=(\d+)(?=,|$)", resources))
        memory = re.search(r"(?:^|,)mem=([^,]*)", resources)
        status = state.split()[0].rstrip("+")
        rows[parent] = {
            "job": parent,
            "index": jobs[parent],
            "state": status,
            "submit": _stamp(submit),
            "start": _stamp(start),
            "end": _stamp(end),
            "seconds": int(elapsed) if elapsed.isdigit() else None,
            "cpu_seconds": _seconds(used) if _stamp(end) is not None else None,
            "cpus": int(counts["cpu"]) if "cpu" in counts else None,
            "gpus": int(counts["gres/gpu"]) if "gres/gpu" in counts else None,
            "memory": _size(memory[1]) if memory else None,
            "node": host if host and not host.startswith(("None", "(null)")) else None,
            "suspended": _seconds(suspended),
        }
    for job, row in rows.items():
        row["max_rss"] = peaks.get(job)
    return list(rows.values())


def accounting(root, uid, cache):
    """Bound accounting traffic, retaining last-known records when Slurm is unavailable."""
    jobs = submissions(root, uid)
    # Status and resource polling share one sacct invocation per ten-second window.
    query = cache.get("jobs")
    if not jobs:
        return jobs, [], None
    if query is None or query.accounting is None:
        return jobs, cache.get("allocations", []), "accounting_unavailable"
    rows = parse(query.accounting, jobs, f"cryox-{uid[:8]}", cache["accounting_user"])
    cache["allocations"] = rows
    return jobs, rows, None
