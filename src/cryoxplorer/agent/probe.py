"""Explicit short Slurm allocation for compute-node checks, separate from read-only preflight."""

import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

from cryoxplorer.agent.planning import scheduler
from cryoxplorer.agent.resources import Resources
from cryoxplorer.store import canonical


def probe(resources: Resources, slurm: dict) -> dict:
    """Allocate one CPU for at most one minute using only the chosen partition, account and GRES."""
    if not isinstance(slurm, dict) or set(slurm) - {"partition", "account", "gres"}:
        raise ValueError("The compute probe accepts partition, account and GRES only")
    scheduler(slurm)
    srun = shutil.which("srun")
    if not srun:
        raise FileNotFoundError("This environment does not have Slurm srun")
    command = [
        srun,
        "--immediate=15",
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
    result = subprocess.run(command, input=canonical(request), text=True, capture_output=True, timeout=90, check=False)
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
    return {
        "node": socket.gethostname(),
        "job": os.environ.get("SLURM_JOB_ID"),
        "visible_gpus": gpu_count,
        **{key: caps[key] for key in ("python", "core", "cpus", "models", "tools", "packages")},
    }


if __name__ == "__main__":
    print(canonical(inspect_node(json.load(sys.stdin))))
