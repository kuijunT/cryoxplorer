"""One formula loop for success-target search and immutable candidate replay."""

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
from cryoxplorer.generation.registry import GENERATORS, prepare_generator
from cryoxplorer.inputs import read_inputs
from cryoxplorer.locking import file_lock
from cryoxplorer.records import (
    SCHEMA, atomic_bytes, cached_progress, canonical, checkpoint, commit_candidate, digest, now, parse_res,
    progress, read_run, write_json, commit_path, component, formula_paths, artifact_path,
)
from cryoxplorer.relaxation.config import RelaxationConfig


@dataclass(frozen=True)
class RunOptions:
    target_successes: int | None = 500
    max_attempts: int = 10000
    chunk_size: int = 1
    candidate_timeout: float = 600
    time_budget_seconds: float | None = None

    def __post_init__(self):
        for key in ("max_attempts", "chunk_size", "target_successes"):
            value = getattr(self, key)
            if value is None and key == "target_successes":
                continue
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{key} must be a positive integer")
        for key in ("candidate_timeout", "time_budget_seconds"):
            value = getattr(self, key)
            if value is None and key == "candidate_timeout":
                raise ValueError("candidate_timeout must be positive and finite")
            if value is not None and (isinstance(value, bool) or not isinstance(value, (float, int))
                                      or not math.isfinite(value) or value <= 0):
                raise ValueError(f"{key} must be positive and finite")


def prepare_run(
    destination: Path | None, config: RelaxationConfig, options: RunOptions = RunOptions(), *,
    formulas=None, csv_paths=None, seed_cell: Path | None = None, input_candidates: Path | None = None,
    generator: str = "airss", ap_executable: str = "ap", generate_only: bool = False,
    workers: int = 1, auto_threads: bool = False, output_dir: Path = Path("data/airss_structures"),
) -> Path:
    """Validate everything before creating one immutable run; no scheduler-specific plan."""
    names, rows, sources = read_inputs(formulas, csv_paths)
    if workers < 1:
        raise ValueError("workers must be positive")
    if auto_threads:
        if config.uses_cuda:
            raise ValueError("Automatic CPU threads do not apply to CUDA")
        cpus = len(os.sched_getaffinity(0))
        count = min(workers, len(names), cpus // config.mkl_num_threads)
        if count < 1:
            raise ValueError("Insufficient CPUs for thread budget")
        config = replace(config, omp_num_threads=cpus // count)
    mode = "replay" if input_candidates is not None else "generate" if generate_only else "search"
    if generate_only and (input_candidates is not None or options.target_successes is not None):
        raise ValueError("Generation-only runs require a fixed attempt budget and no input library")
    if generator not in GENERATORS:
        raise ValueError(f"Unknown generator: {generator}")
    executable = shutil.which(ap_executable)
    if executable is None:
        raise FileNotFoundError(f"AP executable not found: {ap_executable}")
    template = None
    libraries = {}
    if mode != "replay":
        if seed_cell is None:
            raise ValueError("Search requires an AIRSS seed cell")
        template = Path(seed_cell).expanduser().read_bytes()
        if not template:
            raise ValueError("Empty generation template")
        template.decode()
    else:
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
    model = config.local_model_path()
    if mode != "generate" and config.backend in {"symmetrix", "torch_sim"} and model is None:
        raise ValueError("Use a local model checkpoint, not a mutable/downloaded model alias")
    model_hashes = {str(model): digest(model)} if model is not None and mode != "generate" else {}
    if model is not None:
        prefix = {"symmetrix": "ase:symmetrix:", "torch_sim": "torch-sim:mace:"}.get(config.backend)
        calculator = prefix + str(model) if prefix else config.calculator.rsplit("@", 1)[0] + "@" + str(model)
        config = replace(config, calculator=calculator)
    output_dir = output_dir.expanduser().absolute()
    if any(path.is_symlink() for path in (output_dir, *output_dir.parents)):
        raise ValueError("Output directory cannot contain a symlink")
    output_dir = output_dir.resolve()
    for formula in names:
        directory = output_dir / formula
        if any(path.is_symlink() for path in (directory, directory / "generation", directory / "generation-orig")):
            raise ValueError("Structure directories cannot be symlinks")
        if mode != "replay" and directory.exists():
            raise FileExistsError(f"Formula output already exists; resume or choose another output root: {directory}")
    destination = (destination or output_dir / ".workflow" / uuid4().hex).expanduser().resolve()
    if any(destination == output_dir / formula or destination.is_relative_to(output_dir / formula)
           for formula in names):
        raise ValueError("Control directory must be outside public formula directories")
    if destination.exists():
        raise FileExistsError(f"Run already exists; use cryox resume: {destination}")
    spec = {**asdict(options), "mode": mode, "generator": generator, "formulas": names,
            "output_dir": str(output_dir), "relaxation": config.to_dict(),
            "ap_executable": str(Path(executable).resolve()),
            "model_hashes": model_hashes, "libraries": libraries, "sources": sources, "input_rows": rows,
            "seed_sha256": hashlib.sha256(template).hexdigest() if template is not None else None}
    record = {"schema_version": SCHEMA, "kind": "workflow", "run_id": uuid4().hex,
              "created_at": now(), "spec": spec, "config_hash": hashlib.sha256(canonical(spec).encode()).hexdigest()}
    import importlib.metadata
    import platform

    versions = {"cryoxplorer_source": "0.2.0", "python": platform.python_version()}
    for package in ("airsspy", "symmetrix", "ase", "pymatgen"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = "unknown"
    record["software"] = {**versions, "ap_launcher_sha256": digest(Path(executable))}
    # Freeze source CSV bytes as well as their parsed rows, without a parallel tasks.tsv.
    snapshots = [(f"source-{i:03d}.csv", Path(source["path"]).read_bytes()) for i, source in enumerate(sources)]
    if any(hashlib.sha256(data).hexdigest() != source["sha256"]
           for (_, data), source in zip(snapshots, sources)):
        raise ValueError("CSV changed during preparation")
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
    launcher_hash = record.get("software", {}).get("ap_launcher_sha256")
    if launcher_hash and digest(Path(record["spec"]["ap_executable"])) != launcher_hash:
        raise ValueError("AP launcher changed since run preparation")
    for path, expected in record["spec"]["model_hashes"].items():
        if digest(Path(path)) != expected:
            raise ValueError(f"Model changed since run preparation: {path}")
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
            {"attempt": batch["start"] + i, "raw": p.name,
             "native": p.name.removesuffix("-orig.cell") if p.name.endswith("-orig.cell") else p.stem,
             "input_sha256": digest(p)} for i, p in enumerate(raw_files)
        ]
        write_json(work / "batch.json", batch)
    return batch["entries"]


def _ingest(work: Path, batch: dict, outcome: dict | None, record: dict, counters: dict) -> list[dict]:
    """Recover complete results after any crash; never count missing interrupted output as a failure."""
    from pymatgen.core import Composition

    entries = _map_outputs(work, batch)
    final = outcome is not None and not outcome["interrupted"] and outcome["reason"] != "environment_error"
    final = final and (outcome["returncode"] == 0 or outcome["reason"] in {"divergence", "candidate_timeout"})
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
        if record["spec"]["mode"] == "generate":
            status = "GENERATED"
        else:
            try:
                parsed = parse_res(result, entry["native"])
                if (Composition(parsed["composition"]).reduced_composition
                        != Composition(batch["formula"]).reduced_composition):
                    raise ValueError("Result composition disagrees with formula")
                status = "CONVERGED" if parsed["converged"] else "NONCONVERGED"
            except (OSError, ValueError, IndexError) as exception:
                error = str(exception)
                if not final:
                    pending.append(entry)
                    continue
                status = "INVALID"
        metadata = {"native_id": entry["native"], "reason": error or (outcome or {}).get("reason", ""),
                    "elapsed_seconds": (outcome or {}).get("elapsed_seconds", 0) / max(1, batch["size"]),
                    "cpu_seconds": (outcome or {}).get("cpu_seconds", 0) / max(1, batch["size"])}
        new = commit_candidate(work.parent, attempt, status, raw=raw, result=result if parsed else None,
                               metadata=metadata, keep_trajectory=record["spec"]["relaxation"]["keep"],
                               failed_result=result if status == "INVALID" else None)
        _add_counter(counters, new)
    if final and outcome["returncode"] == 0:
        known = {entry["attempt"] for entry in entries}
        for attempt in range(batch["start"], batch["start"] + batch["size"]):
            if attempt not in known:
                if commit_path(work.parent, attempt).exists():
                    continue
                new = commit_candidate(work.parent, attempt, "GENERATION_FAILED", metadata={
                    "reason": "AP produced no candidate", "elapsed_seconds": outcome["elapsed_seconds"] / batch["size"],
                    "cpu_seconds": outcome.get("cpu_seconds", 0) / batch["size"]
                })
                _add_counter(counters, new)
    elif final and not entries and outcome["reason"] in {"candidate_timeout", "divergence"}:
        # A timeout before buildcell writes its first file must still consume a bounded attempt.
        attempt = batch["start"]
        if not commit_path(work.parent, attempt).exists():
            new = commit_candidate(work.parent, attempt, "GENERATION_FAILED", metadata={
                "reason": outcome["reason"], "elapsed_seconds": outcome["elapsed_seconds"],
                "cpu_seconds": outcome.get("cpu_seconds", 0),
            })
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


def _prepare_batch(root: Path, record: dict, formula: str, start: int, size: int) -> tuple[Path, dict]:
    spec = record["spec"]
    work = root / formula / ".work"
    work.mkdir()
    try:
        batch = {"formula": formula, "start": start, "size": size, "operation": "search"}
        if spec["mode"] == "replay":
            batch.update(operation="relax", entries=[])
            (work / "inputs").mkdir()
            for i, source in enumerate(spec["libraries"][formula][start - 1:start - 1 + size]):
                name = component(Path(source["path"]).stem)
                destination = work / f"{name}.cell"
                atomic_bytes(destination, Path(source["path"]).read_bytes())
                if digest(destination) != source["sha256"]:
                    raise ValueError("Frozen replay input hash mismatch")
                shutil.copyfile(destination, work / "inputs" / destination.name)
                batch["entries"].append({"attempt": start + i, "raw": destination.name, "native": name,
                                          "input_sha256": source["sha256"]})
        else:
            prepare_generator(spec["generator"], formula, (root / "inputs/seed.cell").read_bytes(), work)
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
    if formula not in record["spec"]["formulas"]:
        raise ValueError("Formula is not in this run")
    cancelled = cancelled or threading.Event()
    directory = root / formula
    with file_lock(root / ".locks" / f"{formula}.lock", blocking=False):
        return _run_formula_locked(root, directory, formula, record, cancelled)


def _run_formula_locked(root, directory, formula, record, cancelled):
    spec = record["spec"]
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

    def save(status, reason=""):
        return checkpoint(directory, {**counters, "wall_seconds": elapsed_before + time.monotonic() - begin},
                          status, reason)

    def check_models():
        if (work / "invalidated.json").exists():
            raise ValueError("In-flight results were invalidated by a model change; use a new run")
        for name, old in model_stats.items():
            current = Path(name).stat()
            if any(getattr(current, field) != getattr(old, field)
                   for field in ("st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")):
                if digest(Path(name)) != spec["model_hashes"][name]:
                    if work.exists():
                        write_json(work / "invalidated.json", {"reason": "model_changed"})
                    raise ValueError("Model changed during execution")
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
            # Publish the formula-specific seed once, using the same generator as AP batches.
            seed_work = directory / ".seed"
            if seed_work.is_symlink():
                raise ValueError("Seed workspace cannot be a symlink")
            seed_work.mkdir(exist_ok=True)
            try:
                seed = prepare_generator(spec["generator"], formula,
                                         (root / "inputs/seed.cell").read_bytes(), seed_work)
                destination = artifact_path(directory, f"{formula}.cell")
                if destination.exists() and destination.read_bytes() != seed.read_bytes():
                    raise FileExistsError(f"Formula seed differs from the frozen run: {destination}")
                if not destination.exists():
                    atomic_bytes(destination, seed.read_bytes())
            finally:
                shutil.rmtree(seed_work)
        model_stats = {name: Path(name).stat() for name in spec["model_hashes"]}
        save("RUNNING")
        while True:
            check_models()
            if work.exists():
                if ap.active_process(work):
                    raise RuntimeError("An AP process still owns the recovery workspace")
                batch = json.loads((work / "batch.json").read_text())
                outcome = json.loads((work / "exit.json").read_text()) if (work / "exit.json").exists() else None
                pending = _ingest(work, batch, outcome, record, counters)
                fatal = outcome is not None and (outcome["reason"] == "environment_error" or
                        outcome["returncode"] and outcome["reason"] not in {
                            "divergence", "candidate_timeout", "interrupted", "time_budget"})
                if fatal and not recovering:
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
                    remaining = None if spec["time_budget_seconds"] is None else (
                        spec["time_budget_seconds"] - elapsed_before - time.monotonic() + begin
                    )
                    if remaining is not None and remaining <= 0:
                        return save("STOPPED", "time_budget")
                    outcome = ap.execute(record, work, "relax", len(pending), cancelled, time_limit=remaining)
                    _ingest(work, batch, outcome, record, counters)
                    if outcome["interrupted"]:
                        return save("STOPPED", outcome["reason"])
                    if outcome["returncode"] and not outcome["reason"] in {"divergence", "candidate_timeout"}:
                        return save("FAILED", outcome["reason"] or f"ap_exit_{outcome['returncode']}")
                    continue
                if outcome is not None and (outcome["reason"] == "environment_error" or
                                            outcome["returncode"] and not outcome["reason"] in {
                                                "divergence", "candidate_timeout", "interrupted"}):
                    return save("FAILED", outcome["reason"] or f"ap_exit_{outcome['returncode']}")
                shutil.rmtree(work)
                save("RUNNING")
            if cancelled.is_set():
                return save("STOPPED", "interrupted")
            if spec["target_successes"] is not None and counters["converged"] >= spec["target_successes"]:
                return save("DONE", "target_reached")
            if counters["attempted"] >= spec["max_attempts"]:
                return save("DONE" if spec["target_successes"] is None else "STOPPED", "attempt_budget")
            if (spec["time_budget_seconds"] is not None
                    and elapsed_before + time.monotonic() - begin >= spec["time_budget_seconds"]):
                return save("STOPPED", "time_budget")
            start = counters["next_attempt"]
            size = min(spec["chunk_size"], spec["max_attempts"] - counters["attempted"])
            if spec["target_successes"] is not None:
                size = min(size, spec["target_successes"] - counters["converged"])
            if spec["mode"] == "replay":
                size = min(size, len(spec["libraries"][formula]) - start + 1)
                if size <= 0:
                    return save("DONE" if spec["target_successes"] is None else "STOPPED", "inputs_exhausted")
            work, batch = _prepare_batch(root, record, formula, start, size)
            remaining = None if spec["time_budget_seconds"] is None else (
                spec["time_budget_seconds"] - elapsed_before - time.monotonic() + begin
            )
            outcome = ap.execute(record, work, batch["operation"], size, cancelled, time_limit=remaining)
            if outcome["reason"] == "time_budget":
                _ingest(work, batch, outcome, record, counters)
                return save("STOPPED", "time_budget")
            # The next iteration commits/reconciles once, including interrupted results.
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        return save("FAILED", str(error))
