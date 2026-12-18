"""Immutable run manifests and public output path resolution."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from cryoxplorer.identity import AUTOMATIC_SCHEMA, TASK_SCHEMA, execution_ids
from cryoxplorer.paths import contains_symlink
from cryoxplorer.store.common import canonical, component

SCHEMA = 3


def read_run(root: Path) -> dict:
    if (root / "run.json").is_symlink():
        raise ValueError("Run manifest cannot be a symlink")
    record = json.loads((root / "run.json").read_text())
    if (record.get("schema_version"), record.get("kind")) not in {
        (SCHEMA, "workflow"),
        (TASK_SCHEMA, "generation-tasks"),
        (AUTOMATIC_SCHEMA, "automatic-search"),
    }:
        raise ValueError(
            f"Only schema-{SCHEMA} workflows, schema-{TASK_SCHEMA} generation-tasks and schema-{AUTOMATIC_SCHEMA} automatic searches are supported; create a new run in a new output root."
        )
    expected = hashlib.sha256(canonical(record["spec"]).encode()).hexdigest()
    if record.get("config_hash") != expected:
        raise ValueError("Run configuration hash mismatch")
    automatic = record["spec"].get("optimization")
    if (record["schema_version"] == AUTOMATIC_SCHEMA) != (automatic is not None):
        raise ValueError("Automatic execution plan and schema do not match")
    if automatic is not None and automatic.get("version") != 1:
        raise ValueError("Unsupported automatic execution plan version")
    if record["schema_version"] == TASK_SCHEMA:
        tasks = record["spec"].get("tasks")
        if not isinstance(tasks, dict) or "formulas" in record["spec"]:
            raise ValueError("Task run requires tasks, not formula identities")
        for key, request in tasks.items():
            if request.get("task_id") != key or request.get("generator") != record["spec"]["generator"]:
                raise ValueError("Task identity/generator mismatch")
    elif "tasks" in record["spec"]:
        raise ValueError("Formula schema cannot contain task identities")
    formulas = execution_ids(record["spec"])
    if not formulas or len(set(formulas)) != len(formulas):
        raise ValueError("Run formulas must be nonempty and unique")
    for formula in formulas:
        component(formula)
    return record


def attempt_limit(spec: dict) -> int | None:
    """New count, or the unchanged count stored by an existing frozen run."""
    return spec["num_structures"] if "num_structures" in spec else spec.get("max_attempts")


def formula_paths(directory: Path, *, manifest: dict | None = None) -> tuple[Path, Path]:
    """Resolve schema-3 formula or schema-4 task output paths from the control manifest."""
    manifest = read_run(directory.parent) if manifest is None else manifest
    formula = component(directory.name)
    if formula not in execution_ids(manifest["spec"]):
        raise ValueError("Formula is not in this run")
    root = Path(manifest["spec"]["output_dir"])
    output = root / "tasks" / formula if "tasks" in manifest["spec"] else root / formula
    if contains_symlink(output):
        raise ValueError("Structure directory cannot contain a symlink")
    backend = component(manifest["spec"]["relaxation"]["backend"])
    return output, output / "relax" / backend / component(manifest["run_id"])


def artifact_path(directory: Path, relative: str, *, manifest: dict | None = None) -> Path:
    output, _ = formula_paths(directory, manifest=manifest)
    path = Path(relative)
    if path.is_absolute() or not path.parts or any(part in {".", ".."} for part in path.parts):
        raise ValueError("Unsafe artifact path")
    target = output / path
    # Check every parent, including ancestors outside the formula directory.
    if contains_symlink(target):
        raise ValueError("Artifact path cannot contain a symlink")
    return target


def commit_path(directory: Path, attempt: int) -> Path:
    return directory / "records" / f"a{attempt:08d}.json"
