"""Run creation: request options, path preflight and the immutable run manifest."""

from __future__ import annotations

import hashlib
import math
import os
import shutil
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from uuid import uuid4

import yaml

from cryoxplorer import __version__
from cryoxplorer.config.generators import DEFAULT_CONFIG_DIR, load_generator_config, normalize_generator_config
from cryoxplorer.generation.registry import generator_assets, generator_kind
from cryoxplorer.identity import AUTOMATIC_SCHEMA, GROUPED_TASK_SCHEMA, TASK_SCHEMA, execution_ids
from cryoxplorer.inputs import read_inputs
from cryoxplorer.optimization.planning import Automatic, build_plan
from cryoxplorer.paths import contains_symlink
from cryoxplorer.relaxation.config import RelaxationConfig
from cryoxplorer.store import SCHEMA, canonical, digest, now, read_run, write_json
from cryoxplorer.tasks import load_task_config, normalize_tasks


@dataclass(frozen=True)
class RunOptions:
    num_structures: int | None = None
    chunk_size: int = 1
    candidate_timeout: float = 600
    max_running_time: float | None = None

    def __post_init__(self):
        for key in ("num_structures", "chunk_size"):
            value = getattr(self, key)
            if value is None and key == "num_structures":
                continue
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{key} must be a positive integer")
        for key in ("candidate_timeout", "max_running_time"):
            value = getattr(self, key)
            if value is None and key == "candidate_timeout":
                raise ValueError("candidate_timeout must be positive and finite")
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or value <= 0
            ):
                raise ValueError(f"{key} must be positive and finite")


@dataclass(frozen=True)
class RunRequest:
    """Every input needed to create one immutable run, without a scheduler-specific plan."""

    config: RelaxationConfig
    destination: Path | None = None
    options: RunOptions = RunOptions()
    formulas: list[str] | None = None
    csv_paths: list[str] | None = None
    seed_cell: Path | None = None
    input_candidates: Path | None = None
    task_config: Path | None = None
    generator: str = "airss"
    generator_config: Path | None = None
    ap_executable: str = "ap"
    generate_only: bool = False
    topn: int | None = None
    workers: int = 1
    auto_threads: bool = False
    output_dir: Path | None = None
    run_id: str | None = None
    seed_text: str | None = None
    generator_data: dict | None = None
    task_rows: list[dict] | None = None
    optimization: Automatic | None = None
    group_task_outputs: bool = False


def validate_run_paths(destination: Path, output_dir: Path, names, mode: str) -> tuple[Path, Path]:
    """Read-only checks shared by CLI preflight and immutable run creation."""
    output_dir = output_dir.expanduser().absolute()
    if contains_symlink(output_dir):
        raise ValueError("Output directory cannot contain a symlink")
    output_dir = output_dir.resolve()
    for formula in names:
        directory = output_dir / formula
        if contains_symlink(directory, directory / "generation"):
            raise ValueError("Structure directories cannot be symlinks")
        if mode != "replay" and directory.exists():
            raise FileExistsError(f"Formula output already exists; resume or choose another output root: {directory}")
    destination = destination.expanduser().absolute()
    if contains_symlink(destination):
        raise ValueError("Control directory cannot contain a symlink")
    destination = destination.resolve()
    if any(
        destination == output_dir / formula or destination.is_relative_to(output_dir / formula) for formula in names
    ):
        raise ValueError("Control directory must be outside public formula directories")
    if destination.exists():
        raise FileExistsError(f"Run already exists; use cryox resume: {destination}")
    for target in (destination, output_dir):
        ancestor = target
        while not ancestor.exists():
            ancestor = ancestor.parent
        if not ancestor.is_dir() or not os.access(ancestor, os.W_OK | os.X_OK):
            raise ValueError(f"Task path has no writable directory ancestor: {target}")
    return destination, output_dir


def prepare_run(
    destination: RunRequest | Path | None = None,
    config: RelaxationConfig | None = None,
    options: RunOptions = RunOptions(),
    **legacy_options,
) -> Path:
    """Create one immutable run from a RunRequest, or from the individual legacy options."""
    if isinstance(destination, RunRequest):
        if config is not None or options != RunOptions() or legacy_options:
            raise TypeError("RunRequest cannot be combined with individual run options")
        return create_run(destination)
    if config is None:
        raise TypeError("config is required when preparing a run from individual options")
    return create_run(RunRequest(config=config, destination=destination, options=options, **legacy_options))


def plan_run(request: RunRequest) -> tuple[Path, dict, list[tuple[str, bytes]]]:
    """Validate inputs and freeze the manifest and snapshots without publishing a run."""
    destination = request.destination
    config = request.config
    options = request.options
    formulas = request.formulas
    csv_paths = request.csv_paths
    seed_cell = request.seed_cell
    input_candidates = request.input_candidates
    task_config = request.task_config
    generator = request.generator
    generator_config = request.generator_config
    ap_executable = request.ap_executable
    generate_only = request.generate_only
    topn = request.topn
    workers = request.workers
    auto_threads = request.auto_threads
    output_dir = request.output_dir
    run_id = request.run_id

    task_input = None
    if request.seed_text is not None and (
        seed_cell is not None or generator != "airss" or task_config is not None or input_candidates is not None
    ):
        raise ValueError("An inline seed requires AIRSS without a seed file, task config or replay")
    inline_files = []
    inline_config = None
    if request.generator_data is not None:
        if task_config is not None or input_candidates is not None or seed_cell is not None or generator == "airss":
            raise ValueError("Inline generator parameters conflict with seed, task files or replay")
        if generator_config is not None:
            raise ValueError("Select either an inline generator or a YAML file")
        source = DEFAULT_CONFIG_DIR / f"{generator}.yaml"
        inline_files.append(("generator.yaml", yaml.safe_dump(request.generator_data).encode()))
        inline_config = normalize_generator_config(
            generator, request.generator_data, source, runtime_options={"topn": topn} if topn is not None else {}
        )
    if request.task_rows is not None:
        if inline_config is None or formulas or csv_paths:
            raise ValueError("Inline tasks need generator parameters and cannot use formula inputs")
        tasks = normalize_tasks(generator, inline_config, request.task_rows)
        data = {"version": 1, "generator": generator, "generator_config": "generator.yaml", "tasks": request.task_rows}
        if topn is not None:
            data["generator_options"] = {"topn": topn}
        task_bytes = yaml.safe_dump(data).encode()
        inline_files.append(("tasks.yaml", task_bytes))
        task_input = {
            "generator": generator,
            "generator_config": inline_config,
            "tasks": tasks,
            "source": {"path": "inputs/tasks.yaml", "sha256": hashlib.sha256(task_bytes).hexdigest()},
        }
    if task_config is not None:
        if (
            formulas
            or csv_paths
            or input_candidates is not None
            or seed_cell is not None
            or generator_config is not None
            or topn is not None
            or generator != "airss"
        ):
            raise ValueError("task_config cannot be combined with formula/CSV/seed/replay/generator options")
        task_input = load_task_config(task_config)
        generator = task_input["generator"]
    kind = generator_kind(generator)
    preserve_raw = input_candidates is None and kind == "candidates"
    if task_input is None:
        names, rows, sources = read_inputs(formulas, csv_paths, preserve_raw=preserve_raw)
    else:
        names, rows, sources = execution_ids(task_input), [], []
    if workers < 1:
        raise ValueError("workers must be positive")
    if auto_threads:
        if config.uses_cuda and not generate_only:
            raise ValueError("Automatic CPU threads do not apply to CUDA")
        cpus = len(os.sched_getaffinity(0))
        count = min(workers, len(names), cpus // config.mkl_num_threads)
        if count < 1:
            raise ValueError("Insufficient CPUs for thread budget")
        config = replace(config, omp_num_threads=cpus // count)
    mode = "replay" if input_candidates is not None else "generate" if generate_only else "search"
    if generate_only and input_candidates is not None:
        raise ValueError("Generation-only runs cannot use an input library")
    if mode == "replay" and (generator_config is not None or topn is not None):
        raise ValueError("Generator configuration does not apply to frozen input_candidates (including topn)")
    # Keep the public topn argument as a forwarding alias; only the Adapter assigns its meaning.
    runtime_options = {"topn": topn} if topn is not None else {}
    if task_input is not None:
        settings = task_input["generator_config"]
    elif inline_config is not None:
        settings = inline_config
    elif mode != "replay":
        settings = load_generator_config(generator, generator_config, runtime_options=runtime_options)
    else:
        settings = {}
    if mode != "replay" and kind == "seed" and options.num_structures is None:
        options = replace(options, num_structures=1)
    generation_formulas = dict.fromkeys(names)
    for row in rows:
        value = row["original_formula"] if preserve_raw else row["formula"]
        if generation_formulas[row["formula"]] not in (None, value):
            raise ValueError("Different original formulas normalize to the same generation task; submit separately")
        generation_formulas[row["formula"]] = value
    if task_input is None and mode != "replay" and generator in {"pyxtal", "crystalflow"}:
        from cryoxplorer.generation.registry import normalize_conditions

        for formula in generation_formulas.values():
            normalize_conditions(generator, "formula", {"formula": formula}, settings)
    assets = generator_assets(generator, settings) if mode != "replay" else {}
    if mode != "replay" and generator in {"mattergen", "crystalflow"} and "model_id" in settings:
        from cryoxplorer.generation.models import verify_model_files

        verify_model_files(settings, assets)
    needs_ap = not (mode == "generate" and kind == "candidates")
    executable = shutil.which(ap_executable) if needs_ap else None
    if needs_ap and executable is None:
        raise FileNotFoundError(f"AP executable not found: {ap_executable}")
    template = None
    libraries = {}
    if mode != "replay" and kind == "seed":
        seed = Path(seed_cell).expanduser().resolve() if seed_cell is not None else Path(settings["seed_cell"])
        settings["seed_cell"] = "inputs/seed.cell" if request.seed_text is not None else str(seed)
        template = seed.read_bytes() if request.seed_text is None else request.seed_text.encode()
        if not template:
            raise ValueError("Empty generation template")
        template.decode()
    elif input_candidates is not None:
        root = Path(input_candidates).expanduser().resolve()
        for formula in names:
            directory = root / formula / "generation"
            if not directory.is_dir():
                directory = root / formula / "candidates"
            if not directory.is_dir() and (root / "run.json").is_file():
                directory = Path(read_run(root)["spec"]["output_dir"]) / formula / "generation"
            files = sorted(p for p in directory.glob("*.cell") if not p.name.endswith("-orig.cell"))
            if not files or any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in files):
                raise ValueError(f"Missing or unsafe frozen candidate library: {directory}")
            libraries[formula] = [{"path": str(p.resolve()), "sha256": digest(p)} for p in files]
    model = config.local_model_path() if mode != "generate" else None
    if mode != "generate" and config.backend in {"symmetrix", "torch_sim"} and model is None:
        raise ValueError("Use a local model checkpoint, not a mutable/downloaded model alias")
    model_hashes = {str(model): digest(model)} if model is not None and mode != "generate" else {}
    if model is not None:
        prefix = {"symmetrix": "ase:symmetrix:", "torch_sim": "torch-sim:mace:"}.get(config.backend)
        calculator = prefix + str(model) if prefix else config.calculator.rsplit("@", 1)[0] + "@" + str(model)
        config = replace(config, calculator=calculator)
    run_id = run_id or uuid4().hex
    task_root = Path(task_config).expanduser().resolve().parent if task_config is not None else Path.cwd()
    if csv_paths:
        task_root = Path(csv_paths[0]).expanduser().resolve().parent
    elif seed_cell is not None and mode != "replay" and kind == "seed":
        task_root = Path(seed_cell).expanduser().resolve().parent
    destination, output_dir = validate_run_paths(
        destination or task_root / "runs" / run_id,
        output_dir if output_dir is not None else task_root / "outputs" / run_id,
        ["tasks/" + key for key in names] if task_input else names,
        mode,
    )
    spec = {
        **asdict(options),
        "mode": mode,
        "generator": generator,
        "formulas": names,
        "generator_config": settings,
        "generation_kind": kind,
        "generation_formulas": generation_formulas,
        "generator_assets": assets,
        "output_dir": str(output_dir),
        "relaxation": config.to_dict(),
        "ap_executable": str(Path(executable).resolve()) if executable else None,
        "model_hashes": model_hashes,
        "libraries": libraries,
        "sources": sources,
        "input_rows": rows,
        "seed_sha256": hashlib.sha256(template).hexdigest() if template is not None else None,
    }
    if task_input is not None:
        spec.pop("formulas")
        spec.pop("generation_formulas")
        spec.update(tasks=task_input["tasks"], task_source=task_input["source"])
    if request.group_task_outputs:
        if task_input is None:
            raise ValueError("Composition layout requires explicit tasks")
        spec["output_layout"] = "composition"
    from cryoxplorer.generation.runtime import validate_configuration

    validate_configuration(spec)
    if request.optimization is not None:
        if (
            auto_threads
            or workers != 1
            or options.chunk_size != 1
            or config.omp_num_threads != 1
            or config.mkl_num_threads != 1
        ):
            raise ValueError("Automatic planning conflicts with manual thread, worker and chunk settings")
        spec["optimization"] = build_plan(spec, request.optimization)
    record = {
        "schema_version": TASK_SCHEMA if task_input else SCHEMA,
        "kind": "generation-tasks" if task_input else "workflow",
        "run_id": run_id,
        "created_at": now(),
        "spec": spec,
        "config_hash": hashlib.sha256(canonical(spec).encode()).hexdigest(),
    }
    if request.group_task_outputs:
        record.update(schema_version=GROUPED_TASK_SCHEMA)
    if request.optimization is not None:
        record.update(schema_version=AUTOMATIC_SCHEMA, kind="automatic-search")
    import importlib.metadata
    import platform

    versions = {"cryoxplorer_source": __version__, "python": platform.python_version()}
    for package in ("airsspy", "symmetrix", "ase", "pymatgen"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = "unknown"
    record["software"] = {**versions, "ap_launcher_sha256": digest(Path(executable)) if executable else None}
    # Freeze source CSV bytes as well as their parsed rows, without a parallel tasks.tsv.
    snapshots = [(f"source-{i:03d}.csv", Path(source["path"]).read_bytes()) for i, source in enumerate(sources)]
    if any(hashlib.sha256(data).hexdigest() != source["sha256"] for (_, data), source in zip(snapshots, sources)):
        raise ValueError("CSV changed during preparation")
    snapshots.extend(inline_files)
    if task_input is not None and not inline_files:
        task_bytes = Path(task_input["source"]["path"]).read_bytes()
        if hashlib.sha256(task_bytes).hexdigest() != task_input["source"]["sha256"]:
            raise ValueError("Task config changed during preparation")
        snapshots.append(("tasks.yaml", task_bytes))
    if template is not None:
        snapshots.append(("seed.cell", template))
    return destination, record, snapshots


def create_run(request: RunRequest, *, expected_hash: str | None = None) -> Path:
    """Publish an immutable run, optionally requiring the exact configuration previewed."""
    destination, record, snapshots = plan_run(request)
    if expected_hash is not None and expected_hash != record["config_hash"]:
        raise ValueError("The inputs or settings changed after preview. Validate again.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    import tempfile

    with tempfile.TemporaryDirectory(prefix=".run-", dir=destination.parent) as temporary:
        stage = Path(temporary) / "run"
        (stage / "inputs").mkdir(parents=True)
        for filename, data in snapshots:
            (stage / "inputs" / filename).write_bytes(data)
        write_json(stage / "run.json", record)
        stage.rename(destination)
    return destination
