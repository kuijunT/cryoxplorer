"""One bounded formula loop for AIRSS attempts and frozen finite candidates."""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import threading
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from uuid import uuid4

from cryoxplorer import ap
from cryoxplorer.candidates import inspect_input
from cryoxplorer.config.generators import load_generator_config
from cryoxplorer.generation.registry import (
    generator_assets,
    generator_kind,
    prepare_generator,
)
from cryoxplorer.inputs import read_inputs
from cryoxplorer.locking import file_lock
from cryoxplorer.records import (
    SCHEMA,
    artifact_path,
    atomic_bytes,
    cached_progress,
    canonical,
    checkpoint,
    commit_candidate,
    commit_path,
    component,
    digest,
    formula_paths,
    now,
    parse_res,
    progress,
    read_run,
    structure_limit,
    write_json,
)
from cryoxplorer.relaxation.config import RelaxationConfig
from cryoxplorer.tasks import (
    TASK_SCHEMA,
    execution_ids,
    fixed_formula,
    generation_formula,
    load_task_config,
)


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


def validate_run_paths(destination: Path, output_dir: Path, names, mode: str):
    """Read-only checks shared by CLI preflight and immutable run creation."""
    output_dir = output_dir.expanduser().absolute()
    if any(path.is_symlink() for path in (output_dir, *output_dir.parents)):
        raise ValueError("Output directory cannot contain a symlink")
    output_dir = output_dir.resolve()
    for formula in names:
        directory = output_dir / formula
        if any(path.is_symlink() for path in (directory, *directory.parents, directory / "generation")):
            raise ValueError("Structure directories cannot be symlinks")
        if mode != "replay" and directory.exists():
            raise FileExistsError(f"Formula output already exists; resume or choose another output root: {directory}")
    destination = destination.expanduser().absolute()
    if any(path.is_symlink() for path in (destination, *destination.parents)):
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
    destination: Path | None,
    config: RelaxationConfig,
    options: RunOptions = RunOptions(),
    *,
    formulas=None,
    csv_paths=None,
    seed_cell: Path | None = None,
    input_candidates: Path | None = None,
    task_config: Path | None = None,
    generator: str = "airss",
    generator_config: Path | None = None,
    ap_executable: str = "ap",
    generate_only: bool = False,
    topn: int | None = None,
    workers: int = 1,
    auto_threads: bool = False,
    output_dir: Path | None = None,
    run_id: str | None = None,
) -> Path:
    """Validate everything before creating one immutable run; no scheduler-specific plan."""
    task_input = None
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
    settings = (
        task_input["generator_config"]
        if task_input is not None
        else load_generator_config(generator, generator_config, runtime_options=runtime_options)
        if mode != "replay"
        else {}
    )
    if mode != "replay" and kind == "seed" and options.num_structures is None:
        options = replace(options, num_structures=1)
    generation_formulas = dict.fromkeys(names)
    for row in rows:
        value = row["original_formula"] if preserve_raw else row["formula"]
        if generation_formulas[row["formula"]] not in (None, value):
            raise ValueError("Different original formulas normalize to the same generation task; submit separately")
        generation_formulas[row["formula"]] = value
    assets = generator_assets(generator, settings) if mode != "replay" else {}
    needs_ap = not (mode == "generate" and kind == "candidates")
    executable = shutil.which(ap_executable) if needs_ap else None
    if needs_ap and executable is None:
        raise FileNotFoundError(f"AP executable not found: {ap_executable}")
    template = None
    libraries = {}
    if mode != "replay" and kind == "seed":
        seed = Path(seed_cell).expanduser().resolve() if seed_cell is not None else Path(settings["seed_cell"])
        settings["seed_cell"] = str(seed)
        template = seed.read_bytes()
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
    from cryoxplorer.generation.runtime import validate_configuration

    validate_configuration(spec)
    record = {
        "schema_version": TASK_SCHEMA if task_input else SCHEMA,
        "kind": "generation-tasks" if task_input else "workflow",
        "run_id": run_id,
        "created_at": now(),
        "spec": spec,
        "config_hash": hashlib.sha256(canonical(spec).encode()).hexdigest(),
    }
    import importlib.metadata
    import platform

    versions = {"cryoxplorer_source": "0.2.0", "python": platform.python_version()}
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
    if task_input is not None:
        task_bytes = Path(task_input["source"]["path"]).read_bytes()
        if hashlib.sha256(task_bytes).hexdigest() != task_input["source"]["sha256"]:
            raise ValueError("Task config changed during preparation")
        snapshots.append(("tasks.yaml", task_bytes))
    destination.parent.mkdir(parents=True, exist_ok=True)
    import tempfile

    with tempfile.TemporaryDirectory(prefix=".run-", dir=destination.parent) as temporary:
        stage = Path(temporary) / "run"
        (stage / "inputs").mkdir(parents=True)
        if template is not None:
            (stage / "inputs/seed.cell").write_bytes(template)
        for filename, data in snapshots:
            (stage / "inputs" / filename).write_bytes(data)
        write_json(stage / "run.json", record)
        stage.rename(destination)
    return destination


def verify_assets(root: Path, record: dict) -> None:
    from cryoxplorer.generation.runtime import verify_runtime

    verify_runtime(record["spec"])
    launcher_hash = record.get("software", {}).get("ap_launcher_sha256")
    if launcher_hash and digest(Path(record["spec"]["ap_executable"])) != launcher_hash:
        raise ValueError("AP launcher changed since run preparation")
    for path, expected in record["spec"]["model_hashes"].items():
        if digest(Path(path)) != expected:
            raise ValueError(f"Model changed since run preparation: {path}")
    for path, expected_hash in record["spec"].get("generator_assets", {}).items():
        if digest(Path(path)) != expected_hash:
            raise ValueError(f"Generator resource changed since run preparation: {path}")
    if "task_source" in record["spec"]:
        if digest(root / "inputs/tasks.yaml") != record["spec"]["task_source"]["sha256"]:
            raise ValueError("Frozen task configuration hash mismatch")
    expected = record["spec"]["seed_sha256"]
    if expected is not None and digest(root / "inputs/seed.cell") != expected:
        raise ValueError("Frozen seed hash mismatch")
    for index, source in enumerate(record["spec"]["sources"]):
        if digest(root / "inputs" / f"source-{index:03d}.csv") != source["sha256"]:
            raise ValueError("Frozen CSV hash mismatch")


def _map_outputs(work: Path, batch: dict) -> list[dict]:
    if "entries" not in batch:
        originals = sorted(work.glob("*-orig.cell"))
        raw_files = originals or sorted(p for p in work.glob("*.cell") if p.stem != batch["formula"])
        if any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in raw_files):
            raise ValueError("Unsafe or empty AP candidate output")
        if len(raw_files) > batch["size"]:
            raise ValueError("AP generated more candidates than the reserved batch")
        batch["entries"] = [
            {
                "attempt": batch["start"] + i,
                "raw": p.name,
                "native": p.name.removesuffix("-orig.cell") if p.name.endswith("-orig.cell") else p.stem,
                "input_sha256": digest(p),
            }
            for i, p in enumerate(raw_files)
        ]
        write_json(work / "batch.json", batch)
    return batch["entries"]


def _ingest(work: Path, batch: dict, outcome: dict | None, record: dict, counters: dict) -> list[dict]:
    """Recover complete results after any crash; never count missing interrupted output as a failure."""
    from pymatgen.core import Composition

    entries = _map_outputs(work, batch)
    final = (
        outcome is not None
        and not outcome["interrupted"]
        and outcome["reason"] != "environment_error"
        and (outcome["returncode"] == 0 or outcome["reason"] in {"divergence", "candidate_timeout"})
    )
    pending = []
    for entry in entries:
        attempt = entry["attempt"]
        committed = commit_path(work.parent, attempt)
        if committed.exists():
            continue
        raw = work / entry["raw"]
        if raw.is_symlink() or digest(raw) != entry["input_sha256"]:
            raise ValueError("In-flight candidate input changed")
        result = work / f"{entry['native']}.res"
        parsed = None
        error = ""
        info, input_error = inspect_input(raw, record["spec"], work.parent.name)
        if input_error:
            status, error = "INVALID", input_error
        elif record["spec"]["mode"] == "generate":
            status = "GENERATED"
        else:
            try:
                parsed = parse_res(result, entry["native"])
                constraint = fixed_formula(record["spec"], work.parent.name)
                if (
                    constraint is not None
                    and Composition(parsed["composition"]).reduced_composition
                    != Composition(constraint).reduced_composition
                ):
                    raise ValueError("Result composition disagrees with formula")
                if "tasks" in record["spec"] and parsed["composition"] != info["composition"]:
                    raise ValueError("Result composition disagrees with actual input")
                status = "CONVERGED" if parsed["converged"] else "NONCONVERGED"
            except (OSError, ValueError, IndexError) as exception:
                parsed = None
                error = str(exception)
                if not final:
                    pending.append(entry)
                    continue
                status = "INVALID"
        metadata = {
            "native_id": entry["native"],
            "reason": error or (outcome or {}).get("reason", ""),
            "elapsed_seconds": (outcome or {}).get("elapsed_seconds", 0) / max(1, batch["size"]),
            "cpu_seconds": (outcome or {}).get("cpu_seconds", 0) / max(1, batch["size"]),
        }
        if "preparation_hash" in batch:
            metadata["preparation_hash"] = batch["preparation_hash"]
        new = commit_candidate(
            work.parent,
            attempt,
            status,
            raw=raw,
            result=result if parsed else None,
            metadata=metadata,
            keep_trajectory=record["spec"]["relaxation"]["keep"],
            failed_result=result if status == "INVALID" else None,
        )
        _add_counter(counters, new)
    if outcome is None or not final:
        return pending
    if outcome["returncode"] == 0:
        known = {entry["attempt"] for entry in entries}
        for attempt in range(batch["start"], batch["start"] + batch["size"]):
            if attempt not in known:
                if commit_path(work.parent, attempt).exists():
                    continue
                new = commit_candidate(
                    work.parent,
                    attempt,
                    "GENERATION_FAILED",
                    metadata={
                        "reason": "AP produced no candidate",
                        "elapsed_seconds": outcome["elapsed_seconds"] / batch["size"],
                        "cpu_seconds": outcome.get("cpu_seconds", 0) / batch["size"],
                    },
                )
                _add_counter(counters, new)
    elif not entries and outcome["reason"] in {"candidate_timeout", "divergence"}:
        # A timeout before buildcell writes its first file must still consume a bounded attempt.
        attempt = batch["start"]
        if not commit_path(work.parent, attempt).exists():
            new = commit_candidate(
                work.parent,
                attempt,
                "GENERATION_FAILED",
                metadata={
                    "reason": outcome["reason"],
                    "elapsed_seconds": outcome["elapsed_seconds"],
                    "cpu_seconds": outcome.get("cpu_seconds", 0),
                },
            )
            _add_counter(counters, new)
    return pending


def _add_counter(counters: dict, new: dict) -> None:
    counters["attempted"] += 1
    counters["converged"] += new["status"] == "CONVERGED"
    counters["generated"] += new["status"] == "GENERATED"
    counters["failed"] += new["status"] in {"INVALID", "NONCONVERGED", "GENERATION_FAILED"}
    counters["next_attempt"] = max(counters["next_attempt"], new["attempt"] + 1)
    counters["statuses"][new["status"]] = counters["statuses"].get(new["status"], 0) + 1
    counters["cpu_seconds"] += new.get("cpu_seconds", 0)
    counters["ap_seconds"] += new.get("elapsed_seconds", 0)


def _prepare_batch(root: Path, record: dict, formula: str, start: int, size: int, library=None) -> tuple[Path, dict]:
    spec = record["spec"]
    work = root / formula / ".work"
    work.mkdir()
    try:
        search_formula = generation_formula(spec, formula) if library is None else formula
        batch = {
            "formula": None if "tasks" in spec and library is not None else search_formula,
            "start": start,
            "size": size,
            "operation": "search",
        }
        if "tasks" in spec:
            batch["task_id"] = formula
        if library is not None:
            batch.update(operation="relax", entries=[])
            (work / "inputs").mkdir()
            for i, source in enumerate(library[start - 1 : start - 1 + size]):
                name = component(Path(source["path"]).stem)
                destination = work / f"{name}.cell"
                atomic_bytes(destination, Path(source["path"]).read_bytes())
                if digest(destination) != source["sha256"]:
                    raise ValueError("Frozen replay input hash mismatch")
                _, error = inspect_input(destination, spec, formula)
                if not error:
                    shutil.copyfile(destination, work / "inputs" / destination.name)
                batch["entries"].append(
                    {"attempt": start + i, "raw": destination.name, "native": name, "input_sha256": source["sha256"]}
                )
        else:
            prepare_generator(
                spec["generator"],
                search_formula,
                (root / "inputs/seed.cell").read_bytes(),
                work,
                spec.get("generator_config", {}),
            )
        write_json(work / "batch.json", batch)
    except BaseException:
        shutil.rmtree(work)
        raise
    return work, batch


def run_formula(root: Path, formula: str, cancelled: threading.Event | None = None) -> dict:
    root = root.expanduser().resolve()
    record = read_run(root)
    if record.get("imported"):
        raise ValueError("Imported historical runs are read-only; replay their candidates into a new run")
    if "tasks" in record["spec"]:
        raise ValueError("Use run_task for a task-identity run")
    if formula not in record["spec"]["formulas"]:
        raise ValueError("Formula is not in this run")
    cancelled = cancelled or threading.Event()
    directory = root / formula
    with file_lock(root / ".locks" / f"{formula}.lock", blocking=False):
        return _run_formula_locked(root, directory, formula, record, cancelled)


def run_task(root: Path, task_id: str, cancelled: threading.Event | None = None) -> dict:
    root = root.expanduser().resolve()
    record = read_run(root)
    if "tasks" not in record["spec"] or task_id not in record["spec"]["tasks"]:
        raise ValueError("Task ID is not in this task run")
    with file_lock(root / ".locks" / f"{task_id}.lock", blocking=False):
        return _run_formula_locked(root, root / task_id, task_id, record, cancelled or threading.Event())


def _run_formula_locked(root, directory, formula, record, cancelled):
    spec = record["spec"]
    limit = structure_limit(spec)
    time_budget = spec.get("max_running_time", spec.get("time_budget_seconds"))
    legacy_target = spec.get("target_successes")
    if directory.is_symlink() or (directory / ".work").is_symlink():
        raise ValueError("Formula workspace cannot be a symlink")
    directory.mkdir(exist_ok=True)
    counters = progress(directory)
    previous = cached_progress(directory)
    try:
        elapsed_before = float(previous.get("wall_seconds", counters["ap_seconds"]))
        if not math.isfinite(elapsed_before) or elapsed_before < 0:
            raise ValueError("Invalid elapsed time cache")
    except (ValueError, TypeError):
        elapsed_before = counters["ap_seconds"]
    begin = time.monotonic()
    work = directory / ".work"
    recovering = work.exists()
    model_stats = {}
    asset_hashes = {**spec["model_hashes"], **spec.get("generator_assets", {})}

    library = None
    preparation_counts = {}

    def save(status, reason="", *, activity_name=None, batch_size=None, cache_only=False):
        if library is not None:
            counters["candidate_count"] = len(library) if limit is None else min(len(library), limit)
        if "tasks" in spec:
            counters.update(
                requested_count=limit, committed_count=counters["attempted"], converged_count=counters["converged"]
            )
            counters.update(preparation_counts)
        activity = None
        if status == "RUNNING" and activity_name is not None:
            activity = {"name": activity_name, "started_at": now()}
            if batch_size is not None:
                activity["batch_size"] = batch_size
        return checkpoint(
            directory,
            {**counters, "wall_seconds": elapsed_before + time.monotonic() - begin},
            status,
            reason,
            activity=activity,
            cache_only=cache_only,
        )

    def check_models():
        if (work / "invalidated.json").exists():
            raise ValueError("In-flight results were invalidated by a model change; use a new run")
        for name, old in model_stats.items():
            current = Path(name).stat()
            if any(
                getattr(current, field) != getattr(old, field)
                for field in ("st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
            ):
                if digest(Path(name)) != asset_hashes[name]:
                    if work.exists():
                        write_json(work / "invalidated.json", {"reason": "model_changed"})
                    raise ValueError("Model/generator resource changed during execution")
                model_stats[name] = current

    try:
        verify_assets(root, record)
        output, _ = formula_paths(directory)
        if spec["mode"] != "replay":
            # Two runs may have been prepared before either creates the public formula directory.
            owner = output.parent / ".workflow" / ".owners" / f"{formula}.json"
            lock = output.parent / ".workflow" / ".locks" / f"{formula}.publish.lock"
            if any(path.is_symlink() for path in (owner, *owner.parents, lock, *lock.parents)):
                raise ValueError("Output ownership paths cannot contain a symlink")
            with file_lock(lock):
                if owner.exists() and json.loads(owner.read_text())["run_id"] != record["run_id"]:
                    raise FileExistsError("Another search owns this formula output; choose a new output directory")
                write_json(owner, {"run_id": record["run_id"], "control_run": str(root)})
            if spec.get("generation_kind", "seed") == "seed":
                # Publish the formula-specific seed once, using the same generator as AP batches.
                seed_work = directory / ".seed"
                if seed_work.is_symlink():
                    raise ValueError("Seed workspace cannot be a symlink")
                seed_work.mkdir(exist_ok=True)
                try:
                    seed = prepare_generator(
                        spec["generator"],
                        generation_formula(spec, formula),
                        (root / "inputs/seed.cell").read_bytes(),
                        seed_work,
                        spec.get("generator_config", {}),
                    )["seed"]
                    destination = artifact_path(directory, f"{formula}.cell")
                    if destination.exists() and destination.read_bytes() != seed.read_bytes():
                        raise FileExistsError(f"Formula seed differs from the frozen run: {destination}")
                    if not destination.exists():
                        atomic_bytes(destination, seed.read_bytes())
                finally:
                    shutil.rmtree(seed_work)
        model_stats = {name: Path(name).stat() for name in asset_hashes}
        save("RUNNING")
        library = spec["libraries"].get(formula) if spec["mode"] == "replay" else None
        preparation_hash = None
        if spec["mode"] != "replay" and spec.get("generation_kind") == "candidates":
            from cryoxplorer.generation.frozen import freeze_candidates

            if cancelled.is_set():
                return save("STOPPED", "interrupted")
            remaining = None if time_budget is None else (time_budget - elapsed_before - time.monotonic() + begin)
            if remaining is not None and remaining <= 0:
                return save("STOPPED", "time_budget")
            frozen = (directory / ".prepared/prepared.json").is_file() or (
                directory / ".preparing/prepared.json"
            ).is_file()
            save("RUNNING", activity_name="checking_candidates" if frozen else "preparing_candidates", cache_only=True)
            library, preparation_hash, outcome = freeze_candidates(
                root, record, formula, cancelled, time_limit=remaining
            )
            if outcome is not None:
                reason = outcome["reason"]
                if reason in {"interrupted", "time_budget"}:
                    return save("STOPPED", reason)
                return save(
                    "FAILED",
                    reason
                    if reason.startswith("generation_")
                    else "generation_" + (reason or f"exit_{outcome['returncode']}"),
                )
            if "tasks" in spec:
                state = json.loads((directory / ".prepared/prepared.json").read_text())
                preparation_counts.update(
                    produced_count=len(state["entries"]),
                    valid_candidate_count=sum(not e.get("input_error") for e in state["entries"]),
                    generator_reported_count=state["generated_count"],
                )
            save(
                "RUNNING", activity_name=("committing_candidates" if spec["mode"] == "generate" else "ready_candidates")
            )
        while True:
            check_models()
            if work.exists():
                if ap.active_process(work):
                    raise RuntimeError("An AP process still owns the recovery workspace")
                batch = json.loads((work / "batch.json").read_text())
                outcome = json.loads((work / "exit.json").read_text()) if (work / "exit.json").exists() else None
                pending = _ingest(work, batch, outcome, record, counters)
                fatal = outcome is not None and (
                    outcome["reason"] == "environment_error"
                    or outcome["returncode"]
                    and outcome["reason"] not in {"divergence", "candidate_timeout", "interrupted", "time_budget"}
                )
                if fatal and not recovering and outcome is not None:
                    return save("FAILED", outcome["reason"] or f"ap_exit_{outcome['returncode']}")
                if fatal:
                    outcome = None
                    (work / "exit.json").unlink(missing_ok=True)
                recovering = False
                if cancelled.is_set():
                    return save("STOPPED", "interrupted")
                if pending:
                    inputs = work / "inputs"
                    shutil.rmtree(inputs, ignore_errors=True)
                    inputs.mkdir()
                    for entry in pending:
                        shutil.copyfile(work / entry["raw"], inputs / f"{entry['native']}.cell")
                    batch.update(operation="relax", size=len(batch["entries"]))
                    write_json(work / "batch.json", batch)
                    (work / "exit.json").unlink(missing_ok=True)
                    remaining = (
                        None if time_budget is None else (time_budget - elapsed_before - time.monotonic() + begin)
                    )
                    if remaining is not None and remaining <= 0:
                        return save("STOPPED", "time_budget")
                    save("RUNNING", activity_name="relaxing", batch_size=len(pending), cache_only=True)
                    outcome = ap.execute(record, work, "relax", len(pending), cancelled, time_limit=remaining)
                    _ingest(work, batch, outcome, record, counters)
                    if outcome["interrupted"]:
                        return save("STOPPED", outcome["reason"])
                    if outcome["returncode"] and outcome["reason"] not in {"divergence", "candidate_timeout"}:
                        return save("FAILED", outcome["reason"] or f"ap_exit_{outcome['returncode']}")
                    continue
                if outcome is not None and (
                    outcome["reason"] == "environment_error"
                    or outcome["returncode"]
                    and outcome["reason"] not in {"divergence", "candidate_timeout", "interrupted"}
                ):
                    return save("FAILED", outcome["reason"] or f"ap_exit_{outcome['returncode']}")
                shutil.rmtree(work)
                save("RUNNING")
            if cancelled.is_set():
                return save("STOPPED", "interrupted")
            # Existing frozen success-target runs keep their original stopping rule.
            if legacy_target is not None and counters["converged"] >= legacy_target:
                return save("DONE", "target_reached")
            if "num_structures" in spec and library is not None and counters["next_attempt"] > len(library):
                return save("DONE" if legacy_target is None else "STOPPED", "inputs_exhausted")
            if limit is not None and counters["attempted"] >= limit:
                reason = "count_reached" if "num_structures" in spec else "attempt_budget"
                return save("DONE" if legacy_target is None else "STOPPED", reason)
            if time_budget is not None and elapsed_before + time.monotonic() - begin >= time_budget:
                return save("STOPPED", "time_budget")
            start = counters["next_attempt"]
            size = spec["chunk_size"] if limit is None else min(spec["chunk_size"], limit - counters["attempted"])
            if legacy_target is not None:
                size = min(size, legacy_target - counters["converged"])
            if library is not None:
                size = min(size, len(library) - start + 1)
                if size <= 0:
                    return save("DONE" if legacy_target is None else "STOPPED", "inputs_exhausted")
            work, batch = _prepare_batch(root, record, formula, start, size, library)
            if preparation_hash is not None:
                batch["preparation_hash"] = preparation_hash
                write_json(work / "batch.json", batch)
            if spec["mode"] == "generate" and library is not None:
                save("RUNNING", activity_name="committing_candidates", batch_size=size, cache_only=True)
                outcome = {"returncode": 0, "reason": "", "interrupted": False, "elapsed_seconds": 0, "cpu_seconds": 0}
                write_json(work / "exit.json", outcome)
                continue
            if library is not None and not list((work / "inputs").glob("*.cell")):
                write_json(
                    work / "exit.json",
                    {"returncode": 0, "reason": "", "interrupted": False, "elapsed_seconds": 0, "cpu_seconds": 0},
                )
                continue
            remaining = None if time_budget is None else (time_budget - elapsed_before - time.monotonic() + begin)
            activity_name = (
                "relaxing"
                if batch["operation"] == "relax"
                else ("generating" if spec["mode"] == "generate" else "searching")
            )
            save("RUNNING", activity_name=activity_name, batch_size=size, cache_only=True)
            outcome = ap.execute(
                record,
                work,
                batch["operation"],
                len(list((work / "inputs").glob("*.cell"))) if library is not None else size,
                cancelled,
                time_limit=remaining,
            )
            if outcome["reason"] == "time_budget":
                _ingest(work, batch, outcome, record, counters)
                return save("STOPPED", "time_budget")
            # The next iteration commits/reconciles once, including interrupted results.
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        return save("FAILED", str(error))
