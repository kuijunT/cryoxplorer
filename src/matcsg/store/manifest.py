"""Immutable run manifests and public output path resolution."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from matcsg.identity import AUTOMATIC_SCHEMA, GROUPED_TASK_SCHEMA, TASK_SCHEMA, TASK_SCHEMAS, execution_ids
from matcsg.paths import contains_symlink
from matcsg.store.common import canonical, component

SCHEMA = 3


class RunSnapshot:
    """Pin a validated manifest for a worker without rereading a large library per attempt."""

    def __init__(self, root: Path):
        self.root = root
        self._signature = self._stat()
        self._record = read_run(root)
        self.read(root)

    def _stat(self) -> tuple[int, ...]:
        info = (self.root / "run.json").lstat()
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    def read(self, root: Path) -> dict:
        """Reject replacement or mutation, including while loading and under the publication lock."""
        if root != self.root or self._stat() != self._signature:
            raise ValueError("Run manifest changed during execution")
        return self._record


def read_run(root: Path) -> dict:
    if (root / "run.json").is_symlink():
        raise ValueError("Run manifest cannot be a symlink")
    record = json.loads((root / "run.json").read_text())
    if (record.get("schema_version"), record.get("kind")) not in {
        (SCHEMA, "workflow"),
        (TASK_SCHEMA, "generation-tasks"),
        (GROUPED_TASK_SCHEMA, "generation-tasks"),
        (AUTOMATIC_SCHEMA, "automatic-search"),
    }:
        raise ValueError(
            f"Only schema-{SCHEMA} workflows, schema-{TASK_SCHEMA} and schema-{GROUPED_TASK_SCHEMA} generation-tasks "
            f"and schema-{AUTOMATIC_SCHEMA} automatic searches are supported. Please create a new run in a new output root."
        )
    expected = hashlib.sha256(canonical(record["spec"]).encode()).hexdigest()
    if record.get("config_hash") != expected:
        raise ValueError("Run configuration hash mismatch")
    automatic = record["spec"].get("optimization")
    if (record["schema_version"] == AUTOMATIC_SCHEMA) != (automatic is not None):
        raise ValueError("Automatic execution plan and schema do not match")
    if automatic is not None:
        from matcsg.optimization.planning import validate_plan

        validate_plan(record["spec"])
    expected_layout = "composition" if record["schema_version"] == GROUPED_TASK_SCHEMA else None
    if record["spec"].get("output_layout") != expected_layout:
        raise ValueError("Output layout and schema do not match")
    if record["schema_version"] in TASK_SCHEMAS:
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
    # An old immutable manifest may still be used by a queued job in its original environment.
    if "cryoxplorer_source" in record.get("software", {}):
        record["imported"] = True
    return record


def attempt_limit(spec: dict) -> int | None:
    """New count, or the unchanged count stored by an existing frozen run."""
    return spec["num_structures"] if "num_structures" in spec else spec.get("max_attempts")


def formula_paths(directory: Path, *, manifest: dict | None = None) -> tuple[Path, Path]:
    """Return the shared task root and its task-wide logs and aggregate directory."""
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


def candidate_paths(output: Path, relaxation: Path, record: dict) -> tuple[Path, Path]:
    """Resolve a candidate's input/result folders relative to the immutable task root."""
    if record["schema_version"] == GROUPED_TASK_SCHEMA:
        group = output / component(record.get("reduced_formula") or "unclassified")
        return group / "generation", group / relaxation.relative_to(output)
    return output / "generation", relaxation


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
