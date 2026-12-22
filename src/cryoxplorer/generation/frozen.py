"""One atomic preparation checkpoint, consumed through Workflow's existing replay batches."""

import hashlib
import json
import shutil
from pathlib import Path

from cryoxplorer import ap
from cryoxplorer.records import canonical, digest


def read_prepared(directory, record, formula):
    path = directory / "prepared.json"
    if directory.is_symlink() or path.is_symlink():
        raise ValueError("Frozen preparation cannot contain symlinks")
    state = json.loads(path.read_text())
    if not isinstance(state, dict) or not isinstance(state.get("preparation_hash"), str):
        raise ValueError("Invalid frozen preparation checkpoint")
    expected = state.pop("preparation_hash")
    if hashlib.sha256(canonical(state).encode()).hexdigest() != expected:
        raise ValueError("Frozen preparation hash mismatch")
    if (
        state["config_hash"] != record["config_hash"]
        or state["task_id" if "tasks" in record["spec"] else "formula"] != formula
    ):
        raise ValueError("Frozen preparation does not belong to this run/formula")
    for committed in (directory.parent / "records").glob("a*.json"):
        if json.loads(committed.read_text()).get("preparation_hash") != expected:
            raise ValueError("Committed candidates disagree with the frozen preparation")
    entries = state["entries"]
    if (
        not isinstance(entries, list)
        or not entries
        or any(
            not isinstance(row, dict) or not isinstance(row.get("path"), str) or not isinstance(row.get("sha256"), str)
            for row in entries
        )
        or len({row["path"] for row in entries}) != len(entries)
    ):
        raise ValueError("Empty or duplicated frozen candidates")
    library = []
    for row in entries:
        relative = Path(row["path"])
        if relative.parent != Path("candidates") or relative.suffix != ".cell":
            raise ValueError("Unsafe frozen candidate path")
        cell = directory / relative
        if cell.parent.is_symlink() or cell.is_symlink() or digest(cell) != row["sha256"]:
            raise ValueError("Frozen candidate hash mismatch")
        if "tasks" in record["spec"]:
            from cryoxplorer.candidates import inspect_input

            info, error = inspect_input(cell, record["spec"], formula)
            if row.get("candidate_id") != cell.stem or row.get("input_info") != info or row.get("input_error") != error:
                raise ValueError("Frozen candidate identity/composition disagrees with structure")
        library.append({"path": str(cell), "sha256": row["sha256"]})
    resources = state["resources"]
    if not isinstance(resources, dict) or any(
        not isinstance(name, str) or not isinstance(value, str) for name, value in resources.items()
    ):
        raise ValueError("Invalid frozen resource hashes")
    for name, value in resources.items():
        if digest(Path(name)) != value:
            raise ValueError(f"Generator resource changed: {name}")
    return library, expected


def _publish_trajectories(frozen: Path, record: dict) -> None:
    """Publish only completed, explicitly requested trajectories beside the private cache."""
    config = record["spec"].get("generator_config", {})
    if not config.get("record_trajectories"):
        return
    source = frozen / "generation-trajectories"
    destination = frozen.parent / source.name
    if source.is_symlink() or destination.is_symlink():
        raise ValueError("Unsafe generation trajectory directory")
    if not source.exists():
        return  # Optional downloads may have been removed after the first publication.
    if destination.exists():
        raise FileExistsError(f"Generation trajectory directory already exists: {destination}")
    count = record["spec"].get("num_structures") or 1
    if not source.is_dir() or len(list(source.iterdir())) != count:
        raise ValueError("Unexpected generation trajectory count")
    for index in range(1, count + 1):
        path = source / f"sample-{index:06d}.extxyz"
        if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1 or not path.stat().st_size:
            raise ValueError(f"Invalid generation trajectory {path.name}")
    source.rename(destination)


def freeze_candidates(root, record, formula, cancelled, *, time_limit=None):
    directory = root / formula
    frozen, work = directory / ".prepared", directory / ".preparing"
    if frozen.exists():
        prepared = read_prepared(frozen, record, formula)
        _publish_trajectories(frozen, record)
        return (*prepared, None)
    if work.is_symlink():
        raise ValueError("Preparation workspace cannot be a symlink")
    if work.exists() and ap.active_process(work):
        raise RuntimeError("A preparation process still owns this workspace")
    if not (work / "prepared.json").exists():
        if any((directory / "records").glob("a*.json")):
            raise ValueError("Missing frozen preparation for committed candidates; refusing regeneration")
        # Only uncommitted staging files are discarded. Successful preparation is never regenerated.
        if work.exists():
            shutil.rmtree(work)
        work.mkdir()
        external = record["spec"].get("generator_config", {}).get("runtime", {}).get("python")
        if external:
            from cryoxplorer.generation.runtime import write_external_request

            write_external_request(record, formula, work)
        outcome = ap.execute(record, work, "prepare", 1, cancelled, time_limit=time_limit)
        if outcome["returncode"] or outcome["reason"]:
            return None, None, outcome
        if external:
            remaining = None if time_limit is None else max(0, time_limit - outcome["elapsed_seconds"])
            outcome = ap.execute(record, work, "finalize", 1, cancelled, time_limit=remaining)
            if outcome["returncode"] or outcome["reason"]:
                return None, None, outcome
    read_prepared(work, record, formula)
    work.rename(frozen)
    _publish_trajectories(frozen, record)
    return (*read_prepared(frozen, record, formula), None)
