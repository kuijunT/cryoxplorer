"""Explicit short Slurm allocation for compute-node checks, separate from read-only preflight."""

import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

from cryoxplorer.agent.planning import scheduler
from cryoxplorer.agent.resources import Resources, check_files
from cryoxplorer.agent.storage import parent_directory, prepare_index
from cryoxplorer.store import canonical


def probe(resources: Resources, slurm: dict, storage: str | None = None, target: dict | None = None) -> dict:
    """Allocate one CPU for at most one minute using only the chosen partition, account and GRES."""
    if not isinstance(slurm, dict) or set(slurm) - {"partition", "account", "gres"}:
        raise ValueError("The compute probe accepts partition, account and GRES only")
    scheduler(slurm)
    if target is not None:
        from cryoxplorer.agent.diagnostics import inspect_environment

        if not isinstance(target, dict):
            raise ValueError("Invalid compute task")
        target = {**target, "slurm": True, "gres": slurm.get("gres", "")}
        # Reject malformed targets before starting the scheduler client.
        inspect_environment(resources, {"target": target, "task_only": True})
    srun = shutil.which("srun")
    if not srun:
        raise FileNotFoundError("This environment does not have Slurm srun")
    # Leave time for a scheduler backfill cycle when probing a shared path.
    wait = 60 if storage is not None else 15
    command = [
        srun,
        f"--immediate={wait}",
        "--nodes=1",
        "--ntasks=1",
        "--cpus-per-task=1",
        "--time=00:01:00",
        "--job-name=cryox-check",
        *(f"--{key}={value}" for key, value in slurm.items()),
        sys.executable,
        "-m",
        "cryoxplorer.agent.probe",
    ]
    request = {"workspace": str(resources.workspace), "models": {k: str(v) for k, v in resources.models.items()}}
    if target is not None:
        request["target"] = target
        request["model_backends"] = resources.model_backends
        request["profiles"] = {
            k: {**p, "path": str(p["path"])} if "path" in p else p
            for k, p in resources.profiles.items()
            if k == target.get("profile")
        }
    with ExitStack() as stack:
        if storage is not None:
            parent = parent_directory(resources, storage)
            if parent == resources.workspace and not parent.exists():
                prepare_index(resources)
            # A path with the same name on two hosts is not evidence of a shared mount.
            marker = stack.enter_context(tempfile.NamedTemporaryFile(dir=parent, prefix=".cryox-check-"))
            token = secrets.token_hex(32)
            marker.write(token.encode())
            marker.flush()
            request["storage"] = {"marker": marker.name, "token": token}
        result = subprocess.run(
            command, input=canonical(request), text=True, capture_output=True, timeout=wait + 75, check=False
        )
    if result.returncode:
        raise RuntimeError(f"Compute-node check failed: {result.stderr[-1200:]}")
    return json.loads(result.stdout)


def inspect_node(request: dict) -> dict:
    """Report node-local visibility. This check never loads a model or starts a calculator."""
    resources = Resources(Path(request["workspace"]), models={k: Path(v) for k, v in request["models"].items()})
    caps = resources.capabilities()
    gpu_count = None
    nvidia = shutil.which("nvidia-smi")
    if nvidia and os.environ.get("SLURM_JOB_GPUS"):
        gpu = subprocess.run(
            [nvidia, "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if gpu.returncode == 0:
            gpu_count = len(gpu.stdout.splitlines())
    report = {
        "node": socket.gethostname(),
        "job": os.environ.get("SLURM_JOB_ID"),
        "visible_gpus": gpu_count,
        **{key: caps[key] for key in ("python", "core", "cpus", "models", "tools", "packages")},
    }
    if "target" in request:
        from dataclasses import replace

        from cryoxplorer.agent.diagnostics import inspect_environment

        profiles = {k: {**p, "path": Path(p["path"])} if "path" in p else p for k, p in request["profiles"].items()}
        result = inspect_environment(
            replace(resources, profiles=profiles, model_backends=request.get("model_backends", {})),
            {"target": request["target"]},
            caps=caps,
            compute=True,
        )
        report["checks"] = [row for row in result["checks"] if row["required"]]
    if "storage" in request:
        marker = Path(request["storage"]["marker"])
        try:
            check_files(marker)
            shared = (
                marker.stat().st_size == 64
                and marker.read_bytes() == request["storage"]["token"].encode()
                and os.access(marker.parent, os.R_OK | os.W_OK | os.X_OK)
            )
        except (OSError, ValueError):
            shared = False
        report["storage"] = {"path": str(marker.parent), "shared": shared}
    return report


if __name__ == "__main__":
    print(canonical(inspect_node(json.load(sys.stdin))))
