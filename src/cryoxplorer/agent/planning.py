"""Translate graphical experiment settings into checked, reproducible core requests."""

import hashlib
import math
import re
import shutil
from pathlib import Path

from cryoxplorer.agent import node
from cryoxplorer.agent.diagnostics import (
    CHECKPOINTS,
    SLURM_TOOLS,
    _check_adapters,
    _gpu_count,
    _torch_cuda,
    checkpoint_digest,
    inspect_environment,
    verify_external,
)
from cryoxplorer.agent.generators import EXTERNAL, structured
from cryoxplorer.agent.resources import Resources, check_files, identifier
from cryoxplorer.generation.airss import render_seed
from cryoxplorer.generation.registry import generator_kind
from cryoxplorer.generation.runtime import resource_requirements
from cryoxplorer.generation.runtime import settings as generator_settings
from cryoxplorer.identity import execution_ids
from cryoxplorer.optimization.planning import automatic_options
from cryoxplorer.relaxation.config import RelaxationConfig, get_relaxation_config
from cryoxplorer.slurm.execution import SlurmOptions
from cryoxplorer.store import canonical, component
from cryoxplorer.workflow import RunOptions, RunRequest
from cryoxplorer.workflow.request import plan_run

SCHEDULER_FIELDS = {"partition", "account", "time_limit", "memory", "gres", "cpus_per_task"}
RELAX_FIELDS = {"optimizer", "fmax", "max_iterations", "pressure_gpa", "device", "batch_size", "keep"}
FORM_FIELDS = {
    "generation",
    "check_environment",
    "name",
    "formulas",
    "seed",
    "profile",
    "workers",
    "options",
    "relaxation",
    "slurm",
    "replay",
    "stage",
    "optimization",
}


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
    model_id = options.pop("model", "")
    if resources.model_backends.get(model_id, backend) != backend:
        raise ValueError("Model is registered for a different backend")
    model = resources.models.get(model_id)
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
    options = RunOptions(**data)
    size = min(options.chunk_size, options.num_structures or options.chunk_size)
    if not math.isfinite(options.candidate_timeout * size):
        raise ValueError("The timeout for one chunk must be finite")
    return options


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
    generator_data, task_rows, topn = None, None, None
    if "generation" in settings:
        if replay_dir is not None or seed is not None or settings.get("replay"):
            raise ValueError("Generator form cannot be combined with replay or AIRSS seed")
        generator, generator_data, task_rows, topn = structured(resources, settings)
    elif replay_dir is not None:
        if profile or seed is not None:
            raise ValueError("Replay cannot override the source generator or seed")
    elif profile:
        if profile not in resources.profiles:
            raise ValueError("Select a registered generation profile without an AIRSS seed")
        preset = resources.profiles[profile]
        if seed is not None and (preset["generator"] != "airss" or preset.get("kind") == "task"):
            raise ValueError("Only a formula AIRSS profile can edit a seed")
        if "config" in preset:
            raise ValueError("Choose a generator mode and parameters for this registration")
        check_files(preset["path"])
        if preset.get("kind") == "task":
            task_config = preset["path"]
        else:
            generator, generator_config = preset["generator"], preset["path"]
    if seed is not None:
        if not isinstance(seed, str) or not seed.strip() or len(seed.encode()) > 262144 or "\0" in seed:
            raise ValueError("Provide a nonempty UTF-8 AIRSS seed up to 256 KiB")
    optimization = None
    if "optimization" in settings:
        optimization = automatic_options(settings["optimization"], scheduler(slurm) if slurm is not None else None)
    return RunRequest(
        optimization=optimization,
        config=config,
        formulas=formulas,
        workers=workers,
        options=_options(settings),
        generator=generator,
        generator_config=generator_config,
        generator_data=generator_data,
        task_rows=task_rows,
        topn=topn,
        task_config=task_config,
        seed_text=seed,
        input_candidates=replay_dir,
        generate_only=not relax.get("backend"),
        destination=resources.workspace / "runs" / uid,
        output_dir=resources.workspace / "outputs" / uid,
        run_id=uid,
    )


def resource_plan(spec: dict, settings: dict, cpu_budget: int | None = None) -> dict:
    """Describe the frozen request without sampling a live node or changing run settings."""
    required = resource_requirements(spec)
    runtime = generator_settings(spec) if spec["mode"] != "replay" else None
    workers = settings.get("workers", 1)
    concurrent = min(workers, len(execution_ids(spec)))
    plan = {
        **required,
        "workers": workers,
        "concurrent": concurrent,
        "generation_device": runtime["device"] if runtime else None,
        "generation_threads": max(runtime["omp_threads"], runtime["mkl_threads"]) if runtime else None,
        "generation_timeout": runtime.get("timeout") if runtime else None,
        "cpu_budget": cpu_budget,
    }
    if settings.get("slurm") is not None:
        if cpu_budget is not None:
            raise ValueError("cpu_budget applies only to direct execution")
        options = scheduler(settings["slurm"])
        plan.update(
            concurrent=min(concurrent, options.array_batch_size),
            cpus_per_task=options.cpus_per_task or required["threads"],
            gpus_per_task=_gpu_count(options.gres or ""),
        )
    if automatic := spec.get("optimization"):
        if cpu_budget is not None:
            raise ValueError("Choose one CPU budget for automatic mode")
        width = max(row["threads"] for row in automatic["systems"])
        concurrent = automatic["concurrent"]
        if automatic["slurm"]:
            concurrent = min(concurrent, SlurmOptions().array_batch_size)
            plan["cpus_per_task"] = max(width, automatic["min_cpus"])
        plan.update(
            automatic=True,
            workers=len(automatic["units"]),
            concurrent=concurrent,
            threads=width,
            cpu_budget=automatic["cpu_budget"],
            gpu_budget=automatic["gpu_budget"],
            systems=automatic["systems"],
            calibration_id=automatic["calibration_id"],
            calibration_cost=automatic["calibration_cost"],
            memory_per_worker=automatic["memory_per_worker"],
        )
    return plan


def _direct_limit(cpu_budget: int | None) -> int:
    """Use the tightest known limit, in whole logical CPUs, never an idle-load sample."""
    hardware = node.worker_hardware()
    limit = hardware["visible"]
    quota = hardware["cpu_limit"]
    if quota is not None:
        limit = min(limit, math.floor(quota))
    if cpu_budget is not None:
        limit = min(limit, _positive(cpu_budget, "cpu_budget"))
    return limit


def preview(resources: Resources, run: RunRequest, settings: dict, *, cpu_budget: int | None = None) -> dict:
    """Run core preflight. Only compact, non-executable settings cross the wire."""
    destination, manifest, snapshots = plan_run(run)
    spec = manifest["spec"]
    if spec["generator"] in EXTERNAL and "generation" in settings:
        name, mode = spec["generator"], settings["generation"]["mode"]
        verify_external(spec["generator_config"], name, mode)
        if _torch_cuda(spec["generator_config"]["runtime"]["python"]) == "cpu":
            raise ValueError("External generator requires a CUDA-enabled PyTorch build")
        if checkpoint_digest(name, spec["generator_config"], spec["generator_assets"]) != CHECKPOINTS[name, mode]:
            raise ValueError("Checkpoint SHA-256 does not match the selected model mode")
    else:
        _check_adapters(spec)
    ids = execution_ids(spec)
    required = resource_plan(spec, settings, cpu_budget)
    slurm = settings.get("slurm")
    if spec["mode"] == "search" and generator_kind(spec["generator"]) == "seed" and run.config.batch_size > 1:
        raise ValueError("Direct AIRSS search relaxes one candidate at a time. Generate and replay for batches.")
    if run.input_candidates is None and spec["generator"] == "airss" and not shutil.which("buildcell"):
        raise FileNotFoundError("AIRSS buildcell is missing from PATH")
    if settings.get("profile") and spec["generator"] != resources.profiles[settings["profile"]]["generator"]:
        raise ValueError("Profile generator disagrees with the task configuration")
    if slurm is None:
        if required["uses_cuda"] and run.workers != 1:
            raise ValueError("A local single GPU run requires workers=1")
        if not required["uses_cuda"] and not shutil.which("taskset"):
            raise FileNotFoundError("Linux taskset is missing")
        limit = required["cpu_limit"] = _direct_limit(cpu_budget)
        threads = required["threads"]
        demand = required["cpu_budget"] if run.optimization else required["concurrent"] * threads
        if demand > limit:
            raise ValueError(f"CPU budget exceeded: {demand} required, {limit} allowed, {threads} per task")
    else:
        if required["cpus_per_task"] < required["threads"]:
            raise ValueError(f"Slurm CPU allocation is below the thread budget of {required['threads']}")
        if required["uses_cuda"] and not required["gpus_per_task"]:
            raise ValueError("Set a Slurm GPU allocation for CUDA")
        for program in SLURM_TOOLS:
            if not shutil.which(program):
                raise FileNotFoundError(f"Slurm executable unavailable: {program}")
    dependencies = []
    if "generation" in settings or settings.get("check_environment"):
        target = {
            "generator": spec["generator"],
            "operation": spec["mode"],
            "mode": settings.get("generation", {}).get("mode", ""),
            "profile": settings.get("profile", ""),
            "backend": run.config.backend,
            "model": settings.get("relaxation", {}).get("model", ""),
            "device": run.config.device.split(":")[0],
            "slurm": slurm is not None,
            "gres": (slurm or {}).get("gres", ""),
        }
        report = inspect_environment(resources, {"target": target, "task_only": True})
        dependencies = report["checks"]
        issues = [
            row["key"] for row in report["checks"] if row["required"] and row["state"] in {"missing", "unregistered"}
        ]
        if issues:
            raise ValueError("Missing or incompatible components: " + ", ".join(issues))
    count = spec["num_structures"]
    attempts = len(ids) * count if count else None
    if spec["mode"] == "replay":
        available = [min(len(rows), count or len(rows)) for rows in spec["libraries"].values()]
        attempts = sum(available)
        required["max_chunk"] = min(spec["chunk_size"], max(available, default=0))
    signature = [settings, manifest["config_hash"], manifest["software"]]
    if dependencies:
        signature.append(dependencies)
    if cpu_budget is not None:
        signature.append(cpu_budget)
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
        "preview": fingerprint(signature),
    }
