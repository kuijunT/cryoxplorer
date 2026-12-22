"""Linux supervisor and single-system worker for bounded CryoXplorer trials."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from collections import deque
from pathlib import Path

from cryoxplorer.agent import sampler
from cryoxplorer.agent.resources import check_files
from cryoxplorer.locking import file_lock
from cryoxplorer.optimization.cache import fingerprint, private_dir
from cryoxplorer.optimization.calibration import compare_system
from cryoxplorer.optimization.trials import MODULE, read
from cryoxplorer.store import write_json
from cryoxplorer.store.common import write_live_json

_ERRORS = (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError)


def _compare(folder: Path, index: int, deadline: float, stop: threading.Event):
    definition = read(folder / "definition.json")
    base = folder / str(index)
    remaining = deadline - time.monotonic()
    timer = threading.Timer(max(0, remaining), stop.set)
    timer.daemon = True
    timer.start()
    try:
        row = compare_system(base, definition, index, stop, deadline)
    except _ERRORS as error:
        traceback.print_exc()
        reason = str(error)
        if reason not in {
            "invalid_candidate",
            "trial_failed",
            "input_changed",
            "model_changed",
            "warmup_mismatch",
            "scientific_mismatch",
            "unequal_warmup",
            "model_or_versions_changed",
            "budget",
        }:
            reason = type(error).__name__
        row = {"source": "fallback", "threads": 1, "reason": reason}
    finally:
        timer.cancel()
    write_json(base / "result.json", row)


def _vram(stop, peak):
    """Sample only the descendants of this one calibration manager."""
    program = shutil.which("nvidia-smi")
    if not program:
        return
    pid = os.getpid()
    start = sampler._stat(pid)[1]
    while not stop.wait(0.5):
        try:
            processes = sampler.process_tree(pid, start, -1)
            _, memory, _ = sampler.gpu_usage(program, processes, pid, start)
            if memory is not None:
                peak[0] = max(peak[0] or 0, memory)
        except (OSError, ValueError, IndexError):
            return


def _launch(folder, index, deadline, cpus):
    folder.joinpath(str(index)).mkdir(mode=0o700)
    taskset = shutil.which("taskset")
    if not taskset:
        raise RuntimeError("Calibration requires taskset")
    command = [
        taskset,
        "--cpu-list",
        ",".join(map(str, cpus)),
        sys.executable,
        "-m",
        MODULE,
        str(folder),
        str(index),
        str(deadline),
    ]
    return subprocess.Popen(command, stdin=subprocess.DEVNULL)


def _collect(folder, active, free, results, state):
    """Acknowledge completed workers, including a result written just before timeout."""
    count = len(results)
    for index, (child, lease, name) in list(active.items()):
        if child.poll() is None:
            continue
        path = folder / str(index) / "result.json"
        if path.exists() and not child.returncode:
            row = read(path)
        else:
            row = {"source": "fallback", "reason": "worker_failed", "threads": 1}
        results[name] = row
        del active[index]
        free.append(lease)
        state["examined"] += 1
        state["completed"] += int(row["source"] in {"measured", "history"})
    return len(results) > count


def _supervise(folder: Path, stop: threading.Event):
    state = read(folder / "state.json")
    definition = read(folder / "definition.json")
    if (
        state["id"] != folder.name
        or definition["id"] != folder.name
        or definition["version"] != 1
        or state["status"] != "PENDING"
    ):
        raise ValueError("Invalid or previously started calibration")
    cpus = sorted(os.sched_getaffinity(0))
    if len(cpus) < definition["cpus"]:
        raise ValueError("Insufficient CPU allocation")
    if definition["manifest"]["spec"]["optimization"]["slurm"]:
        if int(os.environ["SLURM_CPUS_PER_TASK"]) != definition["cpus"]:
            raise ValueError("Slurm allocation changed")
    width = definition["per_task"]
    free = deque(cpus[i : i + width] for i in range(0, definition["cpus"], width))
    started = time.time()
    begin = time.monotonic()
    # Leave time for AP's termination handler and the final checkpoint.
    # Queue time, active work and cleanup have independent clocks.
    limit = begin + definition["seconds"]
    reserve = min(6.0, max(0.8, definition["seconds"] * 0.1))
    deadline = limit - min(reserve, definition["seconds"] / 2)
    names = definition["manifest"]["spec"]["formulas"]
    waiting = deque(enumerate(names))
    active = {}
    results = {}
    peak = [None]
    state.update(
        status="RUNNING",
        node=os.uname().nodename,
        started=started,
        queue_seconds=max(0.0, started - definition["created"]) if os.environ.get("SLURM_JOB_ID") else 0,
    )
    write_live_json(folder / "state.json", state)
    if state["gpus"]:
        threading.Thread(target=_vram, args=(stop, peak), daemon=True).start()
    last = begin
    reason = "DONE"
    try:
        while waiting or active:
            cancelled = stop.is_set() or (folder / "cancel.json").exists()
            if cancelled or time.monotonic() >= deadline:
                reason = "CANCELLED" if cancelled else "BUDGET"
                break
            while waiting and free and time.monotonic() < deadline and not stop.is_set():
                index, name = waiting.popleft()
                lease = free.popleft()
                child = _launch(folder, index, deadline, lease)
                active[index] = (child, lease, name)
            changed = _collect(folder, active, free, results, state)
            current = time.monotonic()
            if (waiting or active) and current < deadline and (changed or current - last > 1):
                if changed:
                    write_live_json(folder / "results.json", results)
                last = current
                _save(folder, state, begin, peak[0])
            if active:
                stop.wait(min(0.1, max(0, deadline - time.monotonic())))
    finally:
        active_end = time.monotonic()
        stop.set()
        for child, _, _ in active.values():
            if child.poll() is None:
                child.terminate()
        grace = min(limit, time.monotonic() + 2)
        for child, _, _ in active.values():
            try:
                child.wait(timeout=max(0.0, grace - time.monotonic()))
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
    _collect(folder, active, free, results, state)
    if reason == "DONE" and any(r.get("reason") == "budget" for r in results.values()):
        reason = "BUDGET"
    write_json(folder / "results.json", results)
    state.update(status=reason, sha256=fingerprint(results), finished=time.time())
    _save(folder, state, begin, peak[0], active_end)


def _save(folder, state, begin, peak, active_end=None):
    total = time.monotonic() - begin
    duration = total if active_end is None else active_end - begin
    state.update(
        elapsed=duration,
        total_seconds=total,
        cleanup_seconds=total - duration,
        vram_bytes=peak,
        cpu_hours=total * state["cpus"] / 3600,
        gpu_hours=total * state["gpus"] / 3600,
    )
    # Progress is disposable. A verified final result must survive a restart.
    publish = write_live_json if active_end is None else write_json
    publish(folder / "state.json", state)


def main():
    """Handle only locally constructed commands. No untrusted shell content is executed."""
    os.umask(0o077)
    folder = private_dir(Path(sys.argv[1]))
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    if len(sys.argv) == 4:
        _compare(folder, int(sys.argv[2]), float(sys.argv[3]), stop)
        return
    check_files(folder / "worker.lock", folder / "cancel.json")
    with file_lock(folder / "worker.lock", blocking=False):
        try:
            _supervise(folder, stop)
        except _ERRORS as error:
            state = read(folder / "state.json")
            if state["status"] in {"PENDING", "RUNNING"}:
                write_json(folder / "state.json", {**state, "status": "FAILED", "reason": type(error).__name__})
            raise


if __name__ == "__main__":
    main()
