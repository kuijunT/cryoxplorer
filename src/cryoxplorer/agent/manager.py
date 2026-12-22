"""Detached supervisor for one workbench run. Keep execution independent of SSH and HTTP."""

import json
import os
import pwd
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from uuid import uuid4

from cryoxplorer.agent.planning import scheduler
from cryoxplorer.agent.resources import check_files, identifier
from cryoxplorer.execution import execute_local
from cryoxplorer.locking import file_lock, lock_is_held
from cryoxplorer.slurm.execution import submit
from cryoxplorer.slurm.scheduler import _run
from cryoxplorer.store import canonical, now, read_run, write_json


def event(control: Path, action: str, **details):
    """Append a non-secret user operation to the permanent experiment history."""
    path = control / "events.jsonl"
    check_files(path)
    result = details.pop("result", "ok")
    record = {
        "time": now(),
        "module": "agent",
        "level": "ERROR" if result in {"error", "FAILED"} else "INFO",
        "experiment": control.name,
        "request_id": details.pop("request_id", uuid4().hex),
        "action": action,
        "result": result,
        **details,
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(canonical(record) + "\n")


def _proc(pid: int) -> Path:
    if type(pid) is not int or pid <= 1:
        raise ValueError("Invalid supervisor process")
    return Path("/proc") / str(pid)


def _start(pid: int) -> str:
    return _proc(pid).joinpath("stat").read_text().rsplit(")", 1)[1].split()[19]


def _boot() -> str:
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def _supervise(root: Path, control: Path, instance: str, workers: int):
    """Own a lifetime lock, and report provenance before starting workers."""
    with file_lock(control / "alive.lock", blocking=False):
        state = {
            "pid": os.getpid(),
            "boot": _boot(),
            "started": _start(os.getpid()),
            "instance": instance,
            "uid": os.getuid(),
            "status": "RUNNING",
            "time": now(),
        }
        path = control / "process.json"
        outcome = "FAILED"
        try:
            stop = control / f"stop-{identifier(instance)}.json"
            success = execute_local(
                root, workers, no_progress=True, on_ready=lambda: write_json(path, state), stop_requested=stop.is_file
            )
            outcome = "DONE" if success else "FAILED"
        except KeyboardInterrupt:
            outcome = "STOPPED"
        finally:
            write_json(path, {**state, "status": outcome, "ended": now()})
            event(control, "finished", result=outcome)


def alive(control: Path) -> bool:
    check_files(control / "alive.lock")
    return lock_is_held(control / "alive.lock", shared=True)


def finished(process: dict) -> bool:
    """Require a final receipt and reject a still-live instance on this Linux boot.

    The caller must also hold the supervisor's exclusive lifetime lock. It
    covers a supervisor on a different host sharing the same workspace.
    """
    if (
        process.get("status") not in {"DONE", "FAILED", "STOPPED"}
        or not process.get("ended")
        or process.get("uid") != os.getuid()
        or type(process.get("pid")) is not int
        or not process.get("boot")
        or not process.get("started")
    ):
        return False
    proc = _proc(process["pid"])
    if process["boot"] != _boot():
        return True
    try:
        fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    except FileNotFoundError:
        return True
    return fields[19] != process["started"] or fields[0] in {"Z", "X"}


def launch(control: Path, root: Path, settings: dict, systemd: bool):
    """Start a fresh session or submit Slurm arrays under the operation lock."""
    if alive(control):
        raise RuntimeError("A supervisor already owns this run")
    workers = settings.get("workers", 1)
    if settings.get("slurm") is not None:
        check_files(root / "worker.sbatch", root / ".locks/submission.lock")
        submit(root, workers, scheduler(settings["slurm"]))
        return
    instance = uuid4().hex
    command = [sys.executable, "-m", "cryoxplorer.agent.manager", str(root), str(control), instance, str(workers)]
    if systemd:
        command = ["systemd-run", "--user", "--scope", "--quiet", f"--unit=cryox-{instance}", *command]
    log = control / "manager.log"
    check_files(log, control / "alive.lock", control / "process.json")
    with log.open("ab") as stream:
        child = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=stream,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    threading.Thread(target=child.wait, daemon=True).start()
    # An acknowledged launch must survive a lost response. Never spawn a second child on timeout.
    for _ in range(200):
        process_file = control / "process.json"
        if process_file.is_file():
            state = json.loads(process_file.read_text())
            if state["instance"] == instance:
                if state["status"] == "FAILED":
                    raise RuntimeError("The supervisor failed. Inspect manager.log before resuming.")
                return
        if child.poll() is not None:
            break
        time.sleep(0.05)
    raise RuntimeError("Supervisor did not acknowledge startup. Inspect manager.log before resuming.")


def _stop_local(root: Path, control: Path):
    """Request cooperative cancellation from this exact supervisor, never signal a numeric PID."""
    check_files(control / "process.json")
    state = json.loads((control / "process.json").read_text())
    pid = state["pid"]
    proc = _proc(pid)
    if not alive(control) or state["status"] != "RUNNING":
        raise RuntimeError("No active supervisor for this run")
    if state["boot"] != _boot() or state["uid"] != os.getuid():
        raise PermissionError("Supervisor belongs to another host or user")
    instance = identifier(state["instance"])
    argv = proc.joinpath("cmdline").read_bytes().split(b"\0")
    prefix = [b"-m", b"cryoxplorer.agent.manager", os.fsencode(root), os.fsencode(control), instance.encode()]
    if proc.stat().st_uid != os.getuid() or _start(pid) != state["started"] or argv[1:6] != prefix:
        raise PermissionError("Supervisor process identity changed")
    write_json(control / f"stop-{instance}.json", {"instance": instance, "requested": now()})


def _stop_slurm(root: Path):
    """Verify stored submission, current Linux owner and job name before cancelling any array."""
    run_id = read_run(root)["run_id"]
    name = f"cryox-{run_id[:8]}"
    jobs = {}
    for path in (root / "submissions").glob("*.json"):
        check_files(path)
        item = json.loads(path.read_text())
        job = item["job_id"]
        if (
            not re.fullmatch(r"[0-9]+", job)
            or f"--job-name={name}" not in item["command"]
            or (item["command"][-3:-1] != [str(root / "worker.sbatch"), str(root)])
        ):
            raise ValueError("Submission identity mismatch")
        jobs[job] = " ".join(item["command"][-3:])
    if not jobs:
        raise RuntimeError("No registered Slurm arrays")
    user = pwd.getpwuid(os.getuid()).pw_name
    queue = _run(
        [
            "squeue",
            "--noheader",
            "--array",
            f"--user={user}",
            f"--jobs={','.join(sorted(jobs))}",
            "--format=%F|%U|%j|%o",
        ]
    )
    verified = set()
    for line in queue.stdout.splitlines():
        job, owner, title, command = line.strip().split("|", 3)
        if job in jobs:
            # Slurm versions differ on whether %o includes the script's arguments.
            if owner != str(os.getuid()) or title != name or command not in {str(root / "worker.sbatch"), jobs[job]}:
                raise PermissionError("Live Slurm job identity mismatch")
            verified.add(job)
    if not verified:
        raise RuntimeError("No matching active Slurm arrays")
    _run(["scancel", f"--user={user}", f"--name={name}", *sorted(verified)])


def stop(control: Path, root: Path, settings: dict):
    """Cancel only this managed run, preserving all committed candidates."""
    if settings.get("slurm") is not None:
        check_files(root / ".locks/submission.lock")
        with file_lock(root / ".locks/submission.lock", blocking=False):
            _stop_slurm(root)
    else:
        _stop_local(root, control)


if __name__ == "__main__":
    _supervise(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
