"""Attach an optional sampler to a locked, verified workbench worker only."""

import json
import os
import resource
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from cryoxplorer.agent import node, sampler
from cryoxplorer.agent.accounting import submissions
from cryoxplorer.agent.resources import check_files
from cryoxplorer.generation.runtime import resource_requirements
from cryoxplorer.paths import contains_symlink

_FAILURES = (
    OSError,
    ValueError,
    RuntimeError,
    KeyError,
    TypeError,
    IndexError,
    AttributeError,
    subprocess.SubprocessError,
)


def _cpu_seconds():
    """Measure this worker and reaped children before waiting for the sampler itself."""
    total = 0
    for source in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN):
        usage = resource.getrusage(source)
        total += usage.ru_utime + usage.ru_stime
    return total


def _identity(root, control, record, key):
    """Bind a worker to its immutable entry and its live supervisor or Slurm submission."""
    path = control / "entry.json"
    check_files(path)
    entry = json.loads(path.read_text())
    if (
        entry["imported"]
        or entry["id"] != root.name
        or entry["run_id"] != record["run_id"]
        or record["run_id"] != root.name
        or entry["run_dir"] != str(root)
        or entry["config_hash"] != record["config_hash"]
        or path.stat().st_uid != os.getuid()
    ):
        raise ValueError("Worker registration mismatch")
    index = entry["systems"].index(key)
    if entry["settings"].get("slurm") is not None:
        job = f"{os.environ['SLURM_ARRAY_JOB_ID']}_{os.environ['SLURM_ARRAY_TASK_ID']}"
        if submissions(root, root.name, per_unit=True).get(job) != record.get("unit_index", index):
            raise ValueError("Worker does not match the registered Slurm array")
        return index, job
    path = control / "process.json"
    check_files(path)
    process = json.loads(path.read_text())
    pid = os.getppid()
    if (
        process["uid"] != os.getuid()
        or process["pid"] != pid
        or process["status"] != "RUNNING"
        or process["started"] != str(sampler._stat(pid)[1])
        or process["boot"] != Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    ):
        raise ValueError("Worker does not belong to this supervisor")
    return index, None


def _launch(root, control, record, key):
    index, job = _identity(root, control, record, key)
    folder = control / "resources" / str(index) / uuid4().hex
    if contains_symlink(folder):
        raise ValueError("Unsafe sampler directory")
    folder.mkdir(mode=0o700, parents=True)
    gpu = resource_requirements(record["spec"])["uses_cuda"]
    parent = os.getpid()
    _, started, ticks, _ = sampler._stat(parent)
    cpus = None if gpu and "unit" not in record else len(os.sched_getaffinity(0))
    if job:
        cpus = int(os.environ["SLURM_CPUS_PER_TASK"]) if os.environ.get("SLURM_CPUS_PER_TASK") else None
    config = {
        "experiment": root.name,
        "instance": folder.name,
        "index": index,
        "part": record.get("unit", {}).get("part", 0),
        "task": key,
        "job": job,
        "node": os.uname().nodename,
        "hardware": node.worker_hardware(),
        "cpus": cpus,
        "uses_gpu": gpu,
        "parent": parent,
        "folder": str(folder),
        "started": started,
        "ticks": ticks,
        "start": time.time(),
        "monotonic": time.monotonic(),
    }
    cpu = _cpu_seconds()
    child = subprocess.Popen(
        [sys.executable, "-I", "-S", "-B", sampler.__file__],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        _send(child, config)
    except _FAILURES:
        _reap(child)
        raise
    return child, config["monotonic"], cpu


def _send(child, data):
    child.stdin.write((json.dumps(data, allow_nan=False) + "\n").encode())
    child.stdin.flush()


def _reap(child):
    try:
        child.stdin.close()
    finally:
        try:
            code = child.wait(timeout=4)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
            raise
        if code:
            raise RuntimeError(f"Sampler exited with code {code}")


@contextmanager
def monitor(root: Path, key: str, record: dict):
    """Never mask a scientific result or exception when monitoring is unavailable."""
    control = root.parent.parent / ".cryoxplorer" / root.name
    result = {}
    launch = None
    try:
        if (control / "entry.json").is_file():
            launch = _launch(root, control, record, key)
    except _FAILURES as error:
        print(f"Resource sampling unavailable ({type(error).__name__})", file=sys.stderr)
    try:
        yield result
    finally:
        if launch is not None:
            child, started, cpu = launch
            try:
                try:
                    _send(
                        child,
                        {
                            "status": result.get("status", "FAILED"),
                            "elapsed": time.monotonic() - started,
                            "cpu_seconds": max(0, _cpu_seconds() - cpu),
                        },
                    )
                finally:
                    _reap(child)
            except _FAILURES as error:
                print(f"Resource sampling incomplete ({type(error).__name__})", file=sys.stderr)
