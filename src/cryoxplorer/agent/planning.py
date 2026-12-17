"""Translate graphical experiment settings into checked, reproducible core requests."""

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

from cryoxplorer.agent.resources import Resources, check_files, identifier
from cryoxplorer.generation.airss import render_seed
from cryoxplorer.generation.registry import generator_kind
from cryoxplorer.generation.runtime import resource_requirements
from cryoxplorer.identity import execution_ids
from cryoxplorer.relaxation.config import RelaxationConfig, get_relaxation_config
from cryoxplorer.slurm.execution import SlurmOptions
from cryoxplorer.store import canonical, component, digest
from cryoxplorer.workflow import RunOptions, RunRequest
from cryoxplorer.workflow.request import plan_run

SCHEDULER_FIELDS = {"partition", "account", "time_limit", "memory", "gres", "cpus_per_task"}
RELAX_FIELDS = {"optimizer", "fmax", "max_iterations", "pressure_gpa", "device", "batch_size", "keep"}
FORM_FIELDS = {"name", "formulas", "seed", "profile", "workers", "options", "relaxation", "slurm", "replay", "stage"}


def fingerprint(value) -> str:
    """Bind a submission to the exact settings and resources checked during preview."""
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _positive(value, key):
    if type(value) is not int or value < 1:
        raise ValueError(f"{key} must be a positive integer")
    return value


def formula_report(formulas: list[str]) -> list[str | None]:
    """Return one canonical name per row, marking invalid rows without losing their positions."""
    from pymatgen.core import Composition

    from cryoxplorer.datasets.schema import normalize_formula

    if not isinstance(formulas, list) or not 1 <= len(formulas) <= 10000:
        raise ValueError("Provide up to 10,000 chemical formulas")
    result = []
    for formula in formulas:
        try:
            if not isinstance(formula, str) or not 0 < len(formula.strip()) <= 256:
                raise ValueError("Invalid formula length")
            Composition(formula, strict=True)
            result.append(component(normalize_formula(formula)))
        except (ValueError, TypeError, OverflowError):
            result.append(None)
    return result


def scheduler(settings: dict) -> SlurmOptions:
    """Only resource flags can originate at the client. Executables and scripts cannot."""
    if not isinstance(settings, dict) or set(settings) - SCHEDULER_FIELDS:
        raise ValueError("Invalid Slurm resource fields")
    for field, value in settings.items():
        if field == "cpus_per_task":
            _positive(value, field)
        elif not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_:.,-]{0,127}", value):
            raise ValueError(f"Invalid Slurm {field}")
    return SlurmOptions(**settings)


def _relaxation(resources: Resources, data: dict):
    if not isinstance(data, dict):
        raise ValueError("Expected relaxation settings")
    options = data.copy()
    backend = options.pop("backend", "")
    omp = _positive(options.pop("omp_num_threads", 1), "OMP threads")
    mkl = _positive(options.pop("mkl_num_threads", 1), "MKL threads")
    if not backend:
        if options:
            raise ValueError("Generation-only runs cannot set relaxation parameters")
        return RelaxationConfig("ase", "ase:unused", omp_num_threads=omp, mkl_num_threads=mkl)
    model = resources.models.get(options.pop("model", ""))
    if not model or not model.is_file():
        raise ValueError("Select a registered, readable model file")
    check_files(model)
    if set(options) - RELAX_FIELDS:
        raise ValueError("Unknown relaxation parameters")
    if not re.fullmatch(r"cpu|cuda(?::\d+)?", options.get("device", "cpu")):
        raise ValueError("Invalid relaxation device")
    return get_relaxation_config(backend, model=model, omp_num_threads=omp, mkl_num_threads=mkl, **options)


def _options(settings: dict) -> RunOptions:
    data = settings.get("options", {})
    if not isinstance(data, dict) or set(data) - {
        "num_structures",
        "candidate_timeout",
        "max_running_time",
        "chunk_size",
    }:
        raise ValueError("Unknown search options")
    return RunOptions(**data)


def request(resources: Resources, uid: str, settings: dict, replay_dir: Path | None = None) -> RunRequest:
    """Build the same RunRequest as the CLI using only registered resources."""
    identifier(uid)
    if not isinstance(settings, dict) or set(settings) - FORM_FIELDS:
        raise ValueError("Unknown experiment fields")
    name = settings.get("name")
    if not isinstance(name, str) or not 0 < len(name.strip()) <= 150 or not name.isprintable():
        raise ValueError("Enter an experiment name of at most 150 characters")
    slurm = settings.get("slurm")
    if slurm is not None:
        scheduler(slurm)
    elif resources.slurm_only:
        raise ValueError("This site permits Slurm jobs only")
    workers = _positive(settings.get("workers", 1), "workers")
    relax = settings.get("relaxation", {})
    config = _relaxation(resources, relax)
    formulas = settings.get("formulas") or None
    if formulas is not None:
        invalid = [i for i, value in enumerate(formula_report(formulas), 1) if not value]
        if invalid:
            raise ValueError(f"Invalid chemical formula at row(s) {invalid[:20]}")
    profile = settings.get("profile")
    seed = settings.get("seed")
    if settings.get("stage") and replay_dir is None:
        raise ValueError("A relaxation stage requires a source experiment")
    generator, generator_config, task_config = "airss", None, None
    if replay_dir is not None:
        if profile or seed is not None:
            raise ValueError("Replay cannot override the source generator or seed")
    elif profile:
        if seed is not None or profile not in resources.profiles:
            raise ValueError("Select a registered generation profile without an AIRSS seed")
        preset = resources.profiles[profile]
        check_files(preset["path"])
        if preset.get("kind") == "task":
            task_config = preset["path"]
        else:
            generator, generator_config = preset["generator"], preset["path"]
    elif seed is not None:
        if not isinstance(seed, str) or not seed.strip() or len(seed.encode()) > 262144 or "\0" in seed:
            raise ValueError("Provide a nonempty UTF-8 AIRSS seed up to 256 KiB")
    return RunRequest(
        config=config,
        formulas=formulas,
        workers=workers,
        options=_options(settings),
        generator=generator,
        generator_config=generator_config,
        task_config=task_config,
        seed_text=seed,
        input_candidates=replay_dir,
        generate_only=not relax.get("backend"),
        destination=resources.workspace / "runs" / uid,
        output_dir=resources.workspace / "outputs" / uid,
        run_id=uid,
    )


def _check_adapters(spec: dict) -> None:
    """Detect stale external installations before allocating a GPU, without importing model code."""
    config = spec.get("generator_config", {})
    expected = config.get("external_files")
    if not expected or spec["mode"] == "replay":
        return
    # Names come only from the registered generator. Use the same isolated interpreter
    # as the bridge, which will independently recheck these files at execution time.
    script = """
import importlib.util, json, sys
paths = []
for name in sys.argv[1:]:
    module = importlib.util.find_spec(name)
    paths.append(module.origin if module else None)
print(json.dumps(paths))
"""
    command = [config["runtime"]["python"], "-I", "-B", "-c", script, *(Path(n).stem for n in expected)]
    info = subprocess.run(command, capture_output=True, text=True, timeout=10, check=True)
    origins = json.loads(info.stdout)
    for name, origin in zip(expected, origins, strict=True):
        if not origin or not Path(origin).is_file() or digest(Path(origin)) != digest(Path(expected[name])):
            raise ValueError(
                f"Missing or mismatched external adapter {name}. "
                "Install the matching cryoxplorer-generators wheel in the selected generator environment."
            )


def preview(resources: Resources, run: RunRequest, settings: dict) -> dict:
    """Run core preflight. Only compact, non-executable settings cross the wire."""
    destination, manifest, snapshots = plan_run(run)
    spec = manifest["spec"]
    _check_adapters(spec)
    ids = execution_ids(spec)
    required = resource_requirements(spec)
    slurm = settings.get("slurm")
    if spec["mode"] == "search" and generator_kind(spec["generator"]) == "seed" and run.config.batch_size > 1:
        raise ValueError("Direct AIRSS search relaxes one candidate at a time. Generate and replay for batches.")
    if run.input_candidates is None and spec["generator"] == "airss" and not shutil.which("buildcell"):
        raise FileNotFoundError("AIRSS buildcell is missing from PATH")
    if settings.get("profile") and spec["generator"] != resources.profiles[settings["profile"]]["generator"]:
        raise ValueError("Profile generator disagrees with the task configuration")
    if slurm is None:
        import os

        if required["uses_cuda"] and run.workers != 1:
            raise ValueError("A local single GPU run requires workers=1")
        if not required["uses_cuda"] and not shutil.which("taskset"):
            raise FileNotFoundError("Linux taskset is missing")
        if min(run.workers, len(ids)) * required["threads"] > len(os.sched_getaffinity(0)):
            raise ValueError("Not enough available logical CPUs for the requested concurrency")
    else:
        options = scheduler(slurm)
        if options.cpus_per_task and options.cpus_per_task < required["threads"]:
            raise ValueError("Slurm CPU allocation is below the thread budget")
        if required["uses_cuda"] and not re.search(r"(?:^|,)gpu(?::[^,:]+)?:[1-9][0-9]*(?:,|$)", options.gres or ""):
            raise ValueError("Set a Slurm GPU allocation for CUDA")
        for program in ("sbatch", "squeue", "sacct", "scancel"):
            if not shutil.which(program):
                raise FileNotFoundError(f"Slurm executable unavailable: {program}")
    count = spec["num_structures"]
    attempts = len(ids) * count if count else None
    if spec["mode"] == "replay":
        attempts = sum(min(len(rows), count or len(rows)) for rows in spec["libraries"].values())
    return {
        "id": run.run_id,
        "systems": ids,
        "normalized": [row["formula"] for row in spec["input_rows"]],
        "attempts": attempts,
        "generator": spec["generator"],
        "mode": spec["mode"],
        "resources": required,
        "seed": next((render_seed(ids[0], data) for key, data in snapshots if key == "seed.cell"), None),
        "run_dir": str(destination),
        "output_dir": spec["output_dir"],
        "config_hash": manifest["config_hash"],
        "preview": fingerprint([settings, manifest["config_hash"], manifest["software"]]),
    }
