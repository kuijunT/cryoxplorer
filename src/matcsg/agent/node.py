"""Linux node readings and the standalone, read-only SSH discovery handshake.

This file is shipped verbatim with the client. It must run with system Python 3.8+
under -I -S before either MATCSG or a scientific environment is available.
"""

from __future__ import annotations

import csv
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path


def _read(path):
    try:
        return Path(path).read_text(errors="replace")
    except OSError:
        return ""


def _model():
    for line in _read("/proc/cpuinfo").splitlines():
        name, _, value = line.partition(":")
        if name.strip() in ("model name", "Hardware"):
            return value.strip()
    return platform.machine()


def _ticks(cpus):
    """Read total and idle Linux ticks on CPUs in the current affinity mask."""
    total = idle = 0
    for line in _read("/proc/stat").splitlines():
        parts = line.split()
        if parts and parts[0] in cpus:
            values = [int(value) for value in parts[1:9]]
            total += sum(values)  # guest and guest_nice are included in user/nice
            idle += sum(values[3:5])
    return total, idle


def _limits():
    """Return the tightest finite ancestor caps, separate from host usage."""
    cpu = memory = current = None
    base = Path("/sys/fs/cgroup")
    for line in _read("/proc/self/cgroup").splitlines():
        if not line.startswith("0::/"):
            continue
        path = Path(line[3:])
        if ".." in path.parts:
            break
        for layer in [path, *path.parents]:
            folder = base / layer.relative_to("/")
            quota = _read(folder / "cpu.max").split()
            if len(quota) == 2 and quota[0].isdigit() and quota[1].isdigit() and int(quota[1]):
                value = int(quota[0]) / int(quota[1])
                cpu = min(value, cpu) if cpu is not None else value
            limit = _read(folder / "memory.max").strip()
            if limit.isdigit() and (memory is None or int(limit) < memory):
                memory = int(limit)
                used = _read(folder / "memory.current").strip()
                current = int(used) if used.isdigit() else None
    return {"cpu_limit": cpu, "memory_limit": memory, "memory_current": current}


def _number(text, scale=1):
    return int(text.strip()) * scale if text.strip().isdigit() else None


def worker_hardware():
    """Describe a worker's affinity and cgroup caps, without sampling unrelated load."""
    limits = _limits()
    return {
        "cpu": _model(),
        "visible": len(os.sched_getaffinity(0)),
        "cpu_limit": limits["cpu_limit"],
        "memory_limit": limits["memory_limit"],
    }


def _gpus():
    """Report visible devices only. Never query other users' process details."""
    program = shutil.which("nvidia-smi")
    if not program:
        return [], "no_driver"
    command = [
        program,
        "--query-gpu=index,uuid,name,utilization.gpu,memory.used,memory.total",
        "--format=csv,noheader,nounits",
    ]
    try:
        output = subprocess.check_output(command, stderr=subprocess.DEVNULL, timeout=3, text=True)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return [], "unavailable"
    records = [fields for fields in csv.reader(output.splitlines(), skipinitialspace=True) if len(fields) == 6]
    masks = []
    for variable in ("CUDA_VISIBLE_DEVICES", "NVIDIA_VISIBLE_DEVICES"):
        mask = os.environ.get(variable)
        if mask is not None and mask != "all":
            masks.append({value.strip() for value in mask.split(",")})
    allocation = os.environ.get("SLURM_STEP_GPUS", os.environ.get("SLURM_JOB_GPUS"))
    if allocation is not None:
        assigned = {v.strip() for v in allocation.split(",")}
        # With device cgroups, both CUDA and NVML can number the assigned cards
        # locally, while Slurm still reports physical indices on the host.
        renumbered = (
            len(assigned) == len(records)
            and all(v.isdigit() for v in assigned)
            and {row[0] for row in records} == {str(i) for i in range(len(records))}
            and "CUDA_VISIBLE_DEVICES" in os.environ
        )
        if not renumbered:
            masks.append(assigned)
    devices = []
    for fields in records:
        index, uuid, name, sm, used, total = fields
        if not index.isdigit() or not all(
            index in mask or any(key.startswith("GPU-") and uuid.startswith(key) for key in mask) for mask in masks
        ):
            continue
        devices.append(
            dict(
                index=int(index),
                name=name,
                utilization=_number(sm),
                used=_number(used, 2**20),
                total=_number(total, 2**20),
            )
        )
    return devices, None if devices else "not_visible"


def snapshot(workspace=None):
    """Read one node, in bytes, logical CPUs and percent, without creating directories."""
    cpus = {f"cpu{cpu}" for cpu in os.sched_getaffinity(0)}
    total, idle = _ticks(cpus)
    started = time.monotonic()
    memory = {}
    for line in _read("/proc/meminfo").splitlines():
        if line.startswith(("MemTotal:", "MemAvailable:")):
            key, value, *_ = line.split()
            memory[key] = int(value) * 1024
    folder = Path(workspace or Path.home())
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    try:
        free = shutil.disk_usage(folder).free
    except OSError:
        free = None
    devices, gpu_status = _gpus()
    time.sleep(max(0, 0.12 - (time.monotonic() - started)))
    end, rest = _ticks(cpus)
    busy = None
    if end > total and 0 <= rest - idle <= end - total:
        busy = round(100 * (1 - (rest - idle) / (end - total)), 1)
    return {
        "timestamp": time.time(),
        "host": platform.node(),
        "os": f"{platform.system()} {platform.release()} · {platform.machine()}",
        "python": platform.python_version(),
        "cpu": _model(),
        "cores": len(cpus),
        "busy": busy,
        "memory": memory.get("MemTotal:"),
        "available": memory.get("MemAvailable:"),
        "disk_free": free,
        "disk_path": str(folder),
        "gpus": devices,
        "gpu_status": gpu_status,
        "slurm": bool(shutil.which("sbatch") and shutil.which("squeue")),
        "tools": {
            name: bool(shutil.which(name)) for name in ("matcsg", "ap", "airss.pl", "buildcell", "sbatch", "squeue")
        },
        **_limits(),
    }


def _entry(directory, program_name="matcsg"):
    """Validate a directory and return only its fixed, trusted bin/matcsg entry."""
    if directory == "":
        program = shutil.which("matcsg")
        if not program or not os.path.isabs(program):
            raise FileNotFoundError("No matcsg in PATH")
        path = Path(program)
    else:
        if (
            not isinstance(directory, str)
            or len(directory) > 512
            or not re.fullmatch(r"(/|~/)[\w./ +\-]+", directory)
            or ".." in Path(directory).parts
        ):
            raise ValueError("Use an absolute directory or ~/path to the environment")
        path = Path(directory).expanduser() / "bin" / program_name
    if not path.is_file() or not os.access(path, os.X_OK):
        raise FileNotFoundError(f"No executable bin/{program_name} in this environment")
    # A site-managed uv may live below directories owned by the cluster
    # administrator. Only the host can designate this trusted installation root.
    managed = os.environ.get("UV_PYTHON_INSTALL_DIR", "")
    root = Path(managed).resolve() if managed.startswith("/") and program_name.startswith("python") else None
    for candidate in (path, path.resolve(strict=True)):
        for part in [candidate, *candidate.parents]:
            info = part.lstat()
            if info.st_uid not in (os.getuid(), 0) or (
                not stat.S_ISLNK(info.st_mode)
                and info.st_mode & 0o022
                and not (stat.S_ISDIR(info.st_mode) and info.st_mode & stat.S_ISVTX)
            ):
                raise PermissionError("Use a trusted environment owned by you or root without shared write access")
            if part == root and info.st_uid == 0 and candidate != path:
                break
    return str(path)


def _candidates():
    """Inspect a bounded list of conventional locations without running discovered code."""
    home = Path.home()
    candidates = ["", "~/.Structure-search", "~/.venv", "~/venv", "~/miniconda3", "~/anaconda3"]
    for parent in (
        "packages",
        ".venvs",
        ".virtualenvs",
        "matcsg-envs",
        ".conda/envs",
        "miniconda3/envs",
        "anaconda3/envs",
        "miniforge3/envs",
        "mambaforge/envs",
    ):
        try:
            with os.scandir(home / parent) as entries:
                for index, entry in enumerate(entries):
                    if index >= 64:
                        break
                    if entry.is_dir(follow_symlinks=False):
                        candidates.append(f"~/{parent}/{entry.name}")
        except OSError:
            continue
    return candidates


def python_environments():
    """Find Python environments without starting their interpreters."""
    found = []
    for directory in _candidates():
        if not directory:
            continue
        try:
            _entry(directory, "python")
        except (OSError, ValueError, RuntimeError):
            continue
        found.append(directory)
    return list(dict.fromkeys(found))


def discover():
    """Find core installations independently of the optional generator interpreters."""
    candidates = _candidates()
    found = []
    seen = set()
    for candidate in candidates:
        try:
            program = _entry(candidate)
        except (OSError, ValueError, RuntimeError):
            continue
        if program not in seen:
            found.append(candidate)
            # PATH can change between logins. Keep the explicit environment
            # selectable even when it also supplies today's default command.
            if candidate:
                seen.add(program)
    return {"node": snapshot(), "environments": found, "interpreters": python_environments()}


def _serve():
    """Switch to the selected agent on this SSH channel, without a shell or activation scripts."""
    if sys.platform != "linux" or sys.version_info < (3, 8):
        raise SystemExit("Linux with Python 3.8+ is required for discovery")
    while raw := sys.stdin.buffer.readline(8193):
        if len(raw) > 8192:
            return
        reply: dict = {"version": 1}
        program = None
        try:
            message = json.loads(raw)
            reply["request_id"] = message["request_id"]
            op = message["op"]
            if message["version"] != 1 or not isinstance(message["data"], dict):
                raise ValueError("Unsupported request")
            if op == "discover":
                reply["result"] = discover()
            elif op == "node":
                reply["result"] = snapshot()
            elif op == "activate":
                program = _entry(message["data"]["directory"])
                reply["result"] = True
            else:
                raise ValueError("Connect to a computational environment first")
        except (KeyError, ValueError, TypeError, RuntimeError, OSError) as error:
            reply["error"] = str(error)[:512]
        print(json.dumps(reply, allow_nan=False), flush=True)
        if program:
            os.environ["PATH"] = os.path.dirname(program) + os.pathsep + os.environ.get("PATH", os.defpath)
            os.execv(program, [program, "agent"])


if __name__ == "__main__":
    _serve()
