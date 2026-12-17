"""The bounded formula loop shared by local and Slurm workers."""

from __future__ import annotations

import json
import math
import shutil
import threading
import time
from pathlib import Path

from cryoxplorer import ap
from cryoxplorer.generation.registry import prepare_generator
from cryoxplorer.identity import generation_formula
from cryoxplorer.locking import file_lock
from cryoxplorer.paths import contains_symlink
from cryoxplorer.store import (
    artifact_path,
    atomic_bytes,
    attempt_limit,
    cached_progress,
    checkpoint,
    digest,
    formula_paths,
    now,
    progress,
    read_run,
    write_json,
)
from cryoxplorer.workflow.ingest import _ingest, _prepare_batch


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


def _run_formula_locked(root: Path, directory: Path, formula: str, record: dict, cancelled: threading.Event) -> dict:
    """Start optional workbench monitoring only after taking the task lock."""
    if root.parent.name == "runs" and len(root.name) == 32:
        from cryoxplorer.agent.monitor import monitor

        with monitor(root, formula, record) as outcome:
            result = _compute(root, directory, formula, record, cancelled)
            outcome["status"] = result["status"]
            return result
    return _compute(root, directory, formula, record, cancelled)


def _compute(root: Path, directory: Path, formula: str, record: dict, cancelled: threading.Event) -> dict:
    spec = record["spec"]
    limit = attempt_limit(spec)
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
            if contains_symlink(owner, lock):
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
