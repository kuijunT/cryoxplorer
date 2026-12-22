"""Durable, cancellable trial requests, separate from all searchable experiments."""

from __future__ import annotations

import json
import math
import os
import pwd
import re
import shlex
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

from cryoxplorer.agent.resources import check_files, identifier
from cryoxplorer.locking import file_lock, lock_is_held
from cryoxplorer.optimization.cache import fingerprint, private_dir, regular, versions
from cryoxplorer.optimization.calibration import settings_with_limits, signature
from cryoxplorer.optimization.planning import local_limits, visible_devices
from cryoxplorer.paths import contains_symlink
from cryoxplorer.slurm.scheduler import _run, query_jobs, submit_job
from cryoxplorer.store import atomic_bytes, write_json
from cryoxplorer.workflow.request import RunRequest, plan_run

TERMINAL = {"DONE", "BUDGET", "CANCELLED", "FAILED"}
MODULE = "cryoxplorer.optimization.trial_worker"


def location(workspace: Path, uid: str) -> Path:
    """Derive trial paths from a site-controlled root and a client request UUID."""
    folder = workspace / ".cryoxplorer" / "calibrations" / identifier(uid)
    if contains_symlink(folder) or ".." in folder.parts:
        raise ValueError("Unsafe calibration directory")
    return folder


def read(path):
    """Only consume private, ordinary files from the current user."""
    if contains_symlink(path):
        raise ValueError("Unsafe calibration record")
    regular(path)
    return json.loads(path.read_text())


def _allocation(plan: dict, total: int, scheduler) -> dict:
    cpu, gpu = plan["cpu_budget"], bool(plan["gpu_budget"])
    widths = [i for i in (1, 2, 4) if i <= cpu]
    size = max(widths[-1], plan["min_cpus"])
    parallel = min(cpu // size, total) if not gpu else 1
    if scheduler:
        # Slurm memory is per trial job. Never multiply a user-specified memory request.
        from cryoxplorer.slurm.execution import memory_bytes

        available = memory_bytes(scheduler.memory) if scheduler.memory else plan["memory_per_worker"]
        parallel = min(parallel, available // plan["memory_per_worker"])
    else:
        _, memory = local_limits()
        parallel = min(parallel, int(memory * 0.85 // plan["memory_per_worker"]) if memory else 1)
    if parallel < 1:
        raise ValueError("Insufficient resources for calibration")
    return dict(cpus=size * parallel, gpus=int(gpu), parallel=parallel, widths=widths, per_task=size)


def _submit(folder, definition, scheduler):
    argv = [sys.executable, "-m", MODULE, str(folder)]
    log = folder / "trial.log"
    check_files(log)
    if not scheduler:
        env = os.environ.copy()
        if definition["gpus"]:
            env["CUDA_VISIBLE_DEVICES"] = visible_devices()[0]
        with log.open("ab") as stream:
            child = subprocess.Popen(
                argv, env=env, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True
            )
        threading.Thread(target=child.wait, daemon=True).start()
        return {"supervisor": child.pid}
    title = "cryox-trial-" + folder.name[:12]
    script = folder / "trial.sbatch"
    source = ""
    if scheduler.activation_script:
        source = "source " + shlex.quote(str(Path(scheduler.activation_script).expanduser().resolve())) + "\n"
    atomic_bytes(script, ("#!/bin/bash\nset -euo pipefail\n" + source + "exec " + shlex.join(argv) + "\n").encode())
    memory = (
        scheduler.memory or f"{math.ceil(definition['manifest']['spec']['optimization']['memory_per_worker'] / 2**20)}M"
    )
    command = [
        scheduler.sbatch,
        "--parsable",
        "--no-requeue",
        "--nodes=1",
        "--ntasks=1",
        f"--job-name={title}",
        f"--output={log}",
        f"--cpus-per-task={definition['cpus']}",
        f"--mem={memory}",
        f"--time={math.ceil(definition['seconds'] / 60) + 2}",
    ]
    for key in ("account", "partition", "exclude", "gres"):
        if value := getattr(scheduler, key):
            command.append(f"--{key}={value}")
    return dict(job_id=submit_job([*command, str(script)]), title=title)


def start(workspace: Path, uid: str, request: RunRequest, seconds=600, *, scheduler=None, reuse=True) -> dict:
    """Publish exactly one request before submission. A lost acknowledgement cannot resubmit it."""
    if type(seconds) is not int or not 1 <= seconds <= 86400 or type(reuse) is not bool:
        raise ValueError("Specify a calibration budget of 1–86400 seconds and a boolean reuse flag")
    if not request.optimization or request.optimization.calibration_id:
        raise ValueError("Start a fresh trial without an existing calibration ID")
    request = settings_with_limits(request, scheduler)
    _, manifest, snapshots = plan_run(request)
    criteria = signature(manifest, scheduler)
    parameters = fingerprint([criteria, seconds, reuse, str(scheduler)])
    folder = location(workspace, uid)
    private_dir(folder.parent)
    private_dir(folder)
    lock = folder / "submit.lock"
    check_files(lock)
    with file_lock(lock):
        if (folder / "definition.json").exists():
            if read(folder / "definition.json")["request"] != parameters:
                raise ValueError("Calibration request ID already used for different settings")
            return status(workspace, uid)
        spec = manifest["spec"]
        total = len(spec["formulas"])
        allocation = _allocation(spec["optimization"], total, scheduler)
        created = time.time()
        definition = dict(
            id=uid,
            version=1,
            created=created,
            request=parameters,
            signature=criteria,
            seconds=seconds,
            reuse=reuse,
            manifest=manifest,
            versions=versions(),
            **allocation,
        )
        state = dict(
            id=uid,
            status="PENDING",
            total=total,
            completed=0,
            examined=0,
            seconds=seconds,
            created=created,
            queue_seconds=0,
            elapsed=0,
            cpu_hours=0,
            gpu_hours=0,
            vram_bytes=None,
            **allocation,
        )
        for name, data in snapshots:
            if name == "seed.cell":
                atomic_bytes(folder / name, data)
        write_json(folder / "state.json", state)
        write_json(folder / "definition.json", definition)
        try:
            job = _submit(folder, definition, scheduler)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            write_json(folder / "state.json", {**state, "status": "FAILED", "reason": "submission_failed"})
            raise
        write_json(folder / "job.json", job)
        return {**state, **({"job_id": job["job_id"]} if "job_id" in job else {})}


def _job(folder):
    path = folder / "job.json"
    if not path.exists():
        return {}
    job = read(path)
    if "job_id" in job and (
        not re.fullmatch(r"[0-9]+", job["job_id"]) or job["title"] != "cryox-trial-" + folder.name[:12]
    ):
        raise ValueError("Unexpected Slurm trial identity")
    return job


def _update_scheduler(folder, job):
    """Read actual billing separately from the bounded work interval, at most every ten seconds."""
    from cryoxplorer.agent.accounting import parse

    cache = folder / "accounting.json"
    check_files(cache)
    if cache.exists():
        previous = read(cache)
        if previous.get("end") or time.time() - previous["checked"] < 10:
            return previous
    user = pwd.getpwuid(os.getuid()).pw_name
    uid = job["job_id"]
    query = query_jobs([uid], accounting_user=user)
    info = {"checked": time.time(), "scheduler_state": query.states.get(uid)}
    rows = parse(query.accounting or "", {uid: 0}, job["title"], user)
    if rows:
        row = rows[0]
        info.update(end=row["end"], node=row["node"])
        if row["end"] and row["seconds"] is not None and row["cpus"]:
            info.update(
                allocated_cpu_hours=row["seconds"] * row["cpus"] / 3600,
                allocated_gpu_hours=row["seconds"] * (row["gpus"] or 0) / 3600,
            )
        if row["start"] and row["submit"]:
            info["queue_seconds"] = max(0, row["start"] - row["submit"])
    write_json(cache, info)
    return info


def status(workspace: Path, uid: str, *, results=False) -> dict:
    """Resume observation after a disconnect without access to arbitrary file paths."""
    folder = location(workspace, uid)
    state = read(folder / "state.json")
    if state["id"] != uid:
        raise ValueError("Calibration identity mismatch")
    job = _job(folder)
    if state["status"] == "PENDING":
        state["queue_seconds"] = max(0.0, time.time() - state["created"]) if job.get("job_id") else 0
    if "job_id" in job:
        state.update(job_id=job["job_id"], **_update_scheduler(folder, job))
        state["billing_pending"] = "allocated_cpu_hours" not in state
    if state["status"] not in TERMINAL:
        check_files(folder / "worker.lock", folder / "cancel.json")
        stopped = (folder / "cancel.json").exists()
        state["cancelling"] = stopped
        lost = state.get("end") or ("job_id" not in job and time.time() - state["created"] > 30)
        if lost and not lock_is_held(folder / "worker.lock", shared=True):
            state.update(
                status="CANCELLED" if stopped else "FAILED", reason="cancelled" if stopped else "worker_exited"
            )
    if results:
        samples = read(folder / "results.json") if (folder / "results.json").exists() else {}
        if state["status"] in {"DONE", "BUDGET"} and fingerprint(samples) != state["sha256"]:
            raise ValueError("Calibration checksum mismatch")
        state["results"] = samples
    return state


def charge(workspace: Path, uid: str, cost: dict) -> dict:
    """Overlay final Slurm billing on a live report without changing a validated request."""
    if not cost.get("billing_pending"):
        return cost
    try:
        current = status(workspace, uid)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError):
        # Accounting outages or a removed calibration must never block monitoring.
        return cost
    if current.get("end") and "allocated_cpu_hours" in current:
        keys = ("allocated_cpu_hours", "allocated_gpu_hours", "queue_seconds")
        return {**cost, **{key: current[key] for key in keys}, "billing_pending": False}
    return cost


def cancel(workspace: Path, uid: str) -> dict:
    """Cancel this calibration only. Never signal an unverified process or scheduler job."""
    folder = location(workspace, uid)
    state = status(workspace, uid)
    if state["status"] in TERMINAL:
        return state
    job = _job(folder)
    if "job_id" in job and state["status"] == "PENDING":
        job_id, title = job["job_id"], job["title"]
        user = pwd.getpwuid(os.getuid()).pw_name
        queue = _run(["squeue", "--noheader", f"--user={user}", f"--jobs={job_id}", "--format=%i|%U|%j|%o"])
        expected = "|".join([job_id, str(os.getuid()), title, str(folder / "trial.sbatch")])
        if queue.stdout.strip() != expected:
            raise PermissionError("Cannot verify live calibration job identity")
        write_json(folder / "cancel.json", {"id": uid})
        _run(["scancel", f"--user={user}", f"--name={title}", job_id])
        state.update(status="CANCELLED", reason="cancelled")
        write_json(folder / "state.json", state)
    else:
        write_json(folder / "cancel.json", {"id": uid})
        state["cancelling"] = True
    return state


def attach(workspace: Path, request: RunRequest, scheduler=None) -> RunRequest:
    """Read validated choices from disk. Unmeasured systems retain conservative defaults."""
    opt = request.optimization
    if not opt or not opt.calibration_id:
        return settings_with_limits(request, scheduler)
    request = settings_with_limits(request, scheduler)
    if not request.optimization:
        raise ValueError("Missing automatic settings")
    opt = request.optimization
    folder = location(workspace, opt.calibration_id)
    definition = read(folder / "definition.json")
    _, manifest, _ = plan_run(request)
    if definition["signature"] != signature(manifest, scheduler):
        raise ValueError("Calibration inputs or runtime changed. Repeat or skip calibration")
    state = read(folder / "state.json")
    if state["id"] != opt.calibration_id or state["status"] not in {"DONE", "BUDGET"}:
        raise ValueError("Calibration is not ready. Wait for completion or skip calibration")
    samples = read(folder / "results.json")
    if fingerprint(samples) != state["sha256"]:
        raise ValueError("Calibration checksum mismatch")
    selected = {
        key: {
            k: row[k]
            for k in ("threads", "fastest", "seconds", "atoms", "rss_bytes", "input", "source", "profile", "hardware")
        }
        for key, row in samples.items()
        if row.get("source") in {"measured", "history"}
    }
    cost = {
        k: state[k]
        for k in ("total", "completed", "status", "elapsed", "queue_seconds", "cpu_hours", "gpu_hours", "vram_bytes")
    }
    # Billing can arrive between validation and submission. Keep it out of the
    # configuration fingerprint and reconcile it only in live reports.
    if scheduler is not None:
        cost["billing_pending"] = True
    tuned = replace(opt, recommendations=selected, calibration_cost=cost)
    updated = replace(request, optimization=tuned)
    if scheduler is not None:
        updated = settings_with_limits(updated, scheduler)
        if not updated.optimization or updated.optimization.min_cpus != opt.min_cpus:
            raise ValueError("Calibration resource requirements changed. Repeat or skip calibration")
    return updated


def main(argv=None) -> int:
    """Return a pending or completed trial by ID, without submitting or resuming a search."""
    import argparse

    parser = argparse.ArgumentParser(prog="cryox calibration")
    parser.add_argument("action", choices=("status", "results", "cancel"))
    parser.add_argument("id", help="ID printed by cryox run --calibrate")
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path.cwd(),
        help="Directory containing .cryoxplorer (default: current directory)",
    )
    args = parser.parse_args(argv)
    workspace = args.workspace.expanduser().absolute()
    if args.action == "cancel":
        state = cancel(workspace, args.id)
    else:
        state = status(workspace, args.id, results=args.action == "results")
    print(json.dumps(state, ensure_ascii=False, allow_nan=False, indent=2))
    return 0
