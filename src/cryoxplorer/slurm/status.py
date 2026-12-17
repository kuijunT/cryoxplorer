"""Observe scheduler jobs without equating job completion with a search target."""

import json
import time
from pathlib import Path

from cryoxplorer.identity import execution_ids, identity_field
from cryoxplorer.locking import lock_is_held
from cryoxplorer.records import cached_progress, read_run
from cryoxplorer.slurm.scheduler import query_jobs


def status(root: Path, *, squeue="squeue", sacct="sacct", scheduler_cache=None) -> dict:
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
    for submission in submissions:
        for index in submission["indices"]:
            latest[index] = submission
    rows = []
    for index, formula in enumerate(execution_ids(record["spec"])):
        row = {"index": index, identity_field(record["spec"]): formula, **cached_progress(root / formula)}
        cached_status = row["status"]
        # Workers hold exclusive locks. A shared probe works with read-only handles on NFS too.
        held = lock_is_held(root / ".locks" / f"{formula}.lock", shared=True)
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
        elif row["status"] == "RUNNING" and not held:
            row.update(status="STOPPED", reason="worker_not_running")
        if not held and cached_status in {"FAILED", "STOPPED"} and row["status"] != cached_status:
            # UI hint only: preserve the scheduler status used to guard against duplicate submission.
            row["display_status"] = cached_status
        rows.append(row)
    return {"run_id": record["run_id"], "tasks": rows, "scheduler_errors": list(jobs.errors)}
