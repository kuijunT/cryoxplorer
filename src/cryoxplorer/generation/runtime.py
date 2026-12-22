"""Optional generation resources; reuse existing executors and AP process supervision."""

import json
import math
import os
import re
import subprocess
from pathlib import Path

MANAGED_ENV = {
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "OMP_PLACES",
    "GOMP_CPU_AFFINITY",
    "KMP_AFFINITY",
    "CUDA_VISIBLE_DEVICES",
    "PYTHONPATH",
    "PYTHONHOME",
    "VIRTUAL_ENV",
    "CONDA_PREFIX",
    "CRYOX_GENERATOR_DEVICE",
    "SYMMETRIX_BACKEND",
    "KOKKOS_NUM_THREADS",
}


def normalize_runtime(data, base):
    allowed = {"omp_threads", "mkl_threads", "device", "cuda_visible_devices", "env", "python", "timeout"}
    if not isinstance(data, dict) or set(data) - allowed:
        raise ValueError("Generator runtime has unsupported fields or is not a mapping")
    result = dict(data)
    for name in ("omp_threads", "mkl_threads"):
        if name in data and (type(data[name]) is not int or data[name] < 1):
            raise ValueError(f"Generator runtime {name} must be a positive integer")
    if "timeout" in data and (
        isinstance(data["timeout"], bool)
        or not isinstance(data["timeout"], (int, float))
        or not math.isfinite(data["timeout"])
        or data["timeout"] <= 0
    ):
        raise ValueError("Generator timeout must be positive and finite")
    if data.get("device", "cpu") not in {"cpu", "cuda"}:
        raise ValueError("Generator device must be cpu or cuda")
    visible = data.get("cuda_visible_devices")
    if visible is not None and (
        not isinstance(visible, str) or not visible.strip() or "," in visible or data.get("device", "cpu") != "cuda"
    ):
        raise ValueError("cuda_visible_devices requires device=cuda and one nonempty device ID")
    env = data.get("env", {})
    if not isinstance(env, dict) or any(
        not isinstance(k, str)
        or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k)
        or not isinstance(v, str)
        or "\x00" in v
        or k in MANAGED_ENV
        for k, v in env.items()
    ):
        raise ValueError("Generator env requires string values and cannot override managed resource variables")
    if "python" in data:
        value = data["python"]
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Generator Python must be an executable path")
        # Preserve venv symlinks: resolving bin/python to the base interpreter loses its environment.
        interpreter = (base / Path(value).expanduser()).absolute()
        if not interpreter.is_file() or not os.access(interpreter, os.X_OK):
            raise ValueError(f"Generator Python is missing or not executable: {interpreter}")
        result["python"] = str(interpreter)
    return result


def settings(spec):
    raw = spec.get("generator_config", {}).get("runtime", {})
    relax = spec["relaxation"]
    return {
        "omp_threads": relax["omp_num_threads"],
        "mkl_threads": relax["mkl_num_threads"],
        "device": "cpu",
        "env": {},
        **raw,
    }


def resource_requirements(spec):
    runtime = settings(spec)
    generates = spec["mode"] != "replay"
    relaxes = spec["mode"] != "generate"
    relax = spec["relaxation"]
    return {
        "threads": max(
            runtime["omp_threads"] if generates else 1,
            runtime["mkl_threads"] if generates else 1,
            relax["omp_num_threads"] if relaxes else 1,
            relax["mkl_num_threads"] if relaxes else 1,
        ),
        "uses_cuda": (generates and runtime["device"] == "cuda") or (relaxes and relax["device"].startswith("cuda")),
    }


def validate_cuda(environment, inherited=None):
    """Check requested visibility, not CUDA model compatibility or exclusive GPU ownership."""
    try:
        probe = subprocess.run(
            ["nvidia-smi", "--query-gpu=index,uuid", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError("Requested CUDA generation/execution has no usable nvidia-smi GPU inventory") from error
    inventory = {}
    for line in probe.stdout.splitlines():
        index, uuid = (part.strip() for part in line.split(",", 1))
        inventory[index] = inventory[uuid] = uuid

    def selected(value):
        tokens = list(inventory) if value is None else [v.strip() for v in value.split(",")]
        if not tokens or any(token not in inventory for token in tokens):
            raise ValueError("Requested CUDA_VISIBLE_DEVICES is empty or contains unavailable GPUs")
        return {inventory[token] for token in tokens}

    requested = selected(environment.get("CUDA_VISIBLE_DEVICES"))
    if inherited is not None and not requested.issubset(selected(inherited)):
        raise ValueError("Generator visibility cannot expand the inherited GPU allocation")


def environment(spec, *, for_core=False):
    runtime = settings(spec)
    env = os.environ.copy()
    inherited = env.get("CUDA_VISIBLE_DEVICES")
    for key in (
        "GOMP_CPU_AFFINITY",
        "KMP_AFFINITY",
        "SYMMETRIX_BACKEND",
        "KOKKOS_NUM_THREADS",
        "SYMMETRIX_JIT_CACHE",
        "AIRSSPY_SYMMETRIX_CACHE",
    ):
        env.pop(key, None)
    env.update(
        CRYOX_GENERATOR_DEVICE=runtime["device"],
        OMP_NUM_THREADS=str(runtime["omp_threads"]),
        MKL_NUM_THREADS=str(runtime["mkl_threads"]),
        OPENBLAS_NUM_THREADS="1",
        NUMEXPR_NUM_THREADS="1",
        OMP_PLACES="threads",
    )
    env.update(runtime["env"])
    if for_core:
        env["CRYOX_GENERATOR_DEVICE"] = "cpu"
    if for_core or runtime["device"] == "cpu":
        env["CUDA_VISIBLE_DEVICES"] = ""
    else:
        if "cuda_visible_devices" in runtime:
            env["CUDA_VISIBLE_DEVICES"] = runtime["cuda_visible_devices"]
        validate_cuda(env, inherited)
    if env.get("SLURM_ARRAY_JOB_ID") and env.get("SLURM_ARRAY_TASK_ID") is not None:
        env["SLURM_JOB_ID"] = f"{env['SLURM_ARRAY_JOB_ID']}_{env['SLURM_ARRAY_TASK_ID']}"
    if runtime.get("python") and not for_core:
        executable = runtime.get("python_info", {}).get("executable", runtime["python"])
        env["PATH"] = str(Path(executable).parent) + os.pathsep + env.get("PATH", "")
        for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "CONDA_PREFIX"):
            env.pop(key, None)
    return env


def validate_configuration(spec):
    """Preflight explicit runtime only; do not probe head-node GPUs for future Slurm jobs."""
    runtime = spec.get("generator_config", {}).get("runtime")
    if spec["mode"] == "replay":
        return
    from cryoxplorer.generation.registry import GENERATORS

    descriptor = GENERATORS[spec["generator"]]
    if "tasks" not in spec and "formula" not in descriptor.modes:
        raise ValueError("Generator does not support formula input; use a task configuration")
    if getattr(descriptor, "requires_external_python", False) and not (runtime or {}).get("python"):
        raise ValueError("Generator requires an external Python in runtime.python")
    if (runtime or {}).get("device", "cpu") not in GENERATORS[spec["generator"]].devices:
        raise ValueError("Generator does not support the requested generation device")
    if not runtime:
        return
    if spec["generation_kind"] == "seed" and spec["mode"] != "generate":
        raise ValueError("Combined seed/search uses relaxation resources; separate generator runtime is unsupported")
    if runtime.get("python"):
        from cryoxplorer.generation.registry import GENERATORS

        if spec["generation_kind"] != "candidates" or not GENERATORS[spec["generator"]].external_adapter:
            raise ValueError("Generator does not declare a finite-candidate external Adapter")
        script = "import json,sys; print(json.dumps({'executable':sys.executable,'prefix':sys.prefix,'version':list(sys.version_info[:3])}))"
        try:
            probe = subprocess.run(
                [runtime["python"], "-I", "-c", script], capture_output=True, text=True, timeout=10, check=True
            )
            info = json.loads(probe.stdout)
            if info["version"] < [3, 10]:
                raise ValueError("External Python requires version >=3.10")
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
            raise ValueError(f"Cannot execute Generator Python {runtime['python']}: {error}") from error
        from cryoxplorer.records import digest

        runtime.update(
            external_adapter=GENERATORS[spec["generator"]].external_adapter,
            python_info=info,
            python_sha256=digest(Path(runtime["python"])),
            bridge_sha256=digest(Path(__file__).with_name("bridge.py")),
        )


def verify_runtime(spec):
    runtime = settings(spec)
    if runtime.get("python"):
        from cryoxplorer.records import digest

        if (
            digest(Path(runtime["python"])) != runtime["python_sha256"]
            or digest(Path(__file__).with_name("bridge.py")) != runtime["bridge_sha256"]
        ):
            raise ValueError("Generator Python or bridge changed since preparation")


def write_external_request(record, key, work):
    from cryoxplorer.generation.registry import algorithm_config
    from cryoxplorer.records import write_json

    spec = record["spec"]
    runtime = settings(spec)
    verify_runtime(spec)
    request = {
        "version": 1,
        "adapter": runtime["external_adapter"],
        "python_info": runtime["python_info"],
        "work": str(work),
        "task": spec.get("tasks", {}).get(key),
        "formula": spec.get("generation_formulas", {}).get(key),
        "config": algorithm_config(spec["generator_config"]),
        "num_structures": spec.get("num_structures"),
        "resource_sha256": spec["generator_assets"],
    }
    write_json(work / "bridge-request.json", request)


def finish_external(record, key, work):
    from cryoxplorer.generation.worker import write_prepared
    from cryoxplorer.records import component

    path = work / "bridge-result.json"
    if path.is_symlink():
        raise ValueError("External manifest cannot be a symlink")
    response = json.loads(path.read_text())
    if (
        not isinstance(response, dict)
        or type(response.get("version")) is not int
        or response.get("version") != 1
        or response.get("python_info") != settings(record["spec"])["python_info"]
        or not isinstance(response.get("cells"), list)
        or not response["cells"]
    ):
        raise ValueError("Invalid external generation manifest/interpreter")
    resources = response.get("resource_sha256")
    if not isinstance(resources, dict) or any(
        not isinstance(k, str) or not isinstance(v, str) for k, v in resources.items()
    ):
        raise ValueError("Invalid external resource manifest")
    if (
        record["spec"]["generator_config"].get("record_trajectories")
        and not (work / "generation-trajectories").is_dir()
    ):
        raise ValueError("Missing requested generation trajectories")
    cells = []
    for name in response["cells"]:
        if not isinstance(name, str):
            raise ValueError("External candidate path must be a string")
        relative = Path(name)
        if relative.parent != Path("candidates") or relative.suffix != ".cell":
            raise ValueError("Unsafe external candidate path")
        component(relative.stem)
        cell = work / relative
        if cell.is_symlink() or cell.parent.is_symlink() or not cell.is_file():
            raise ValueError("External candidates must be regular files")
        cells.append(cell)
    write_prepared(record, key, work, {**response, "kind": "candidates", "cells": cells})
