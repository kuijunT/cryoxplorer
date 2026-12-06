"""Immutable candidate commits and recoverable formula progress; no scheduler state."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from cryoxplorer.tasks import TASK_SCHEMA, execution_ids, identity_field

SCHEMA = 3
TERMINAL = {"CONVERGED", "NONCONVERGED", "INVALID", "GENERATION_FAILED", "GENERATED"}


def now() -> str:
    return datetime.now(UTC).isoformat()


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as handle:
        for data in iter(lambda: handle.read(1024 * 1024), b""):
            result.update(data)
    return result.hexdigest()


def component(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.()-]*", value):
        raise ValueError(f"Unsafe path component: {value!r}")
    return value


def atomic_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".commit-", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path: Path, value) -> None:
    atomic_bytes(path, (canonical(value) + "\n").encode())


def read_run(root: Path) -> dict:
    if (root / "run.json").is_symlink():
        raise ValueError("Run manifest cannot be a symlink")
    record = json.loads((root / "run.json").read_text())
    if (record.get("schema_version"), record.get("kind")) not in {
        (SCHEMA, "workflow"),
        (TASK_SCHEMA, "generation-tasks"),
    }:
        raise ValueError(
            f"Only schema-{SCHEMA} workflows and schema-{TASK_SCHEMA} generation-tasks are supported; create a new run in a new output root."
        )
    expected = hashlib.sha256(canonical(record["spec"]).encode()).hexdigest()
    if record.get("config_hash") != expected:
        raise ValueError("Run configuration hash mismatch")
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


def structure_limit(spec: dict) -> int | None:
    """New count, or the unchanged count stored by an existing frozen run."""
    return spec["num_structures"] if "num_structures" in spec else spec.get("max_attempts")


def parse_res(path: Path, expected_id: str | None = None) -> dict:
    """Validate the RES envelope, finite cell/coordinates/energy and explicit convergence."""
    lines = [line.split() for line in path.read_text().splitlines() if line.strip()]
    if not lines or lines[0][0] != "TITL" or lines[-1] != ["END"]:
        raise ValueError(f"Incomplete RES: {path}")
    title = lines[0]
    if len(title) < 8 or (expected_id is not None and title[1] != expected_id):
        raise ValueError(f"Invalid RES title or candidate ID: {path}")
    energy, natoms = float(title[4]), int(title[7])
    if not math.isfinite(energy) or natoms < 1:
        raise ValueError("Invalid RES energy or atom count")
    cell = next((row for row in lines if row[0] == "CELL"), [])
    values = [float(x) for x in cell[1:8]]
    if len(values) != 7 or not all(math.isfinite(x) for x in values):
        raise ValueError("Invalid RES cell")
    if min(values[:4]) <= 0 or any(not 0 < x < 180 for x in values[4:]):
        raise ValueError("Invalid RES lattice parameters")
    cosines = [math.cos(math.radians(x)) for x in values[4:]]
    if 1 + 2 * math.prod(cosines) - sum(x * x for x in cosines) <= 0:
        raise ValueError("Singular RES lattice")
    species = []
    for name in next((row[1:] for row in lines if row[0] == "SFAC"), []):
        if re.fullmatch(r"[A-Z][a-z]?", name) is None:
            break
        species.append(name)
    if not species:
        raise ValueError("Invalid RES species")
    atoms = []
    inside = False
    for row in lines:
        if row[0] == "SFAC":
            inside = True
        elif inside and row[0] not in {"REM", "END", "LATT", "SYMM", "FVAR"}:
            if len(row) < 5 or not 1 <= int(row[1]) <= len(species):
                raise ValueError("Invalid RES atom")
            if not all(math.isfinite(float(x)) for x in row[2:5]):
                raise ValueError("Nonfinite RES coordinates")
            atoms.append(species[int(row[1]) - 1])
    if len(atoms) != natoms:
        raise ValueError("RES atom count disagrees with coordinates")
    convergence = next(
        (row[4] for row in lines if row[:4] == ["REM", "ML", "Relax", "converged"] and len(row) == 5), None
    )
    if convergence not in {"True", "False"}:
        raise ValueError("RES is missing an explicit convergence flag")
    return {
        "converged": convergence == "True",
        "energy_ev": energy,
        "atom_count": natoms,
        "composition": dict(Counter(atoms)),
    }


def formula_paths(directory: Path, *, manifest: dict | None = None) -> tuple[Path, Path]:
    """Resolve schema-3 formula or schema-4 task output paths from the control manifest."""
    manifest = read_run(directory.parent) if manifest is None else manifest
    formula = component(directory.name)
    if formula not in execution_ids(manifest["spec"]):
        raise ValueError("Formula is not in this run")
    root = Path(manifest["spec"]["output_dir"])
    output = root / "tasks" / formula if "tasks" in manifest["spec"] else root / formula
    if any(path.is_symlink() for path in (output, *output.parents)):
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
    for candidate in (target, *target.parents):
        if candidate.is_symlink():
            raise ValueError("Artifact path cannot contain a symlink")
    return target


def commit_path(directory: Path, attempt: int) -> Path:
    return directory / "records" / f"a{attempt:08d}.json"


def commit_candidate(
    formula_dir: Path,
    attempt: int,
    status: str,
    *,
    raw: Path | None = None,
    result: Path | None = None,
    metadata: dict | None = None,
    keep_trajectory: bool = False,
    failed_result: Path | None = None,
) -> dict:
    """Keep native filenames; a durable intent makes interrupted publication safely resumable."""
    from cryoxplorer.locking import file_lock

    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1 or status not in TERMINAL:
        raise ValueError("Invalid candidate attempt or status")
    for path in (formula_dir, formula_dir / "records"):
        if path.is_symlink():
            raise ValueError("Candidate store directories cannot be symlinks")
    manifest = read_run(formula_dir.parent)
    task_run = manifest["schema_version"] == TASK_SCHEMA
    reserved = {
        "composition",
        "atom_count",
        "reduced_formula",
        "input_composition",
        "input_error",
        "task_id",
        "run_id",
        "generator",
        "generation_mode",
        "generator_assets",
        "task_config_hash",
    }
    if task_run and any(key in reserved or key.endswith(("_path", "_sha256")) for key in metadata or {}):
        raise ValueError("Candidate metadata cannot declare reserved identity/composition fields")
    target = commit_path(formula_dir, attempt)
    if target.exists():
        stored = json.loads(target.read_text())
        validate_commit(formula_dir, stored)
        if task_run and (
            stored["status"] != status
            or (raw is not None and digest(raw) != stored.get("input_sha256"))
            or ((metadata or {}).get("native_id") not in (None, stored["candidate_id"]))
        ):
            raise ValueError("Duplicate candidate submission disagrees with committed identity")
        return stored
    candidate_id = component((metadata or {}).get("native_id") or (raw.stem if raw else f"attempt-{attempt}"))
    output, relaxation = formula_paths(formula_dir)
    record = {
        **(metadata or {}),
        "schema_version": manifest["schema_version"],
        "candidate_id": candidate_id,
        "attempt": attempt,
        "status": status,
        "committed_at": now(),
    }
    if task_run:
        request = manifest["spec"]["tasks"][formula_dir.name]
        record.update(
            task_id=formula_dir.name,
            run_id=manifest["run_id"],
            task_config_hash=hashlib.sha256(canonical(request).encode()).hexdigest(),
            generator=request["generator"],
            generation_mode=request["generation_mode"],
            generator_assets=manifest["spec"]["generator_assets"],
        )
    artifacts = {}

    def add(key, destination, data):
        relative = destination.relative_to(output).as_posix()
        artifact_path(formula_dir, relative)
        record[key + "_path"] = relative
        record[key + "_sha256"] = hashlib.sha256(data).hexdigest()
        artifacts[relative] = data

    if raw is not None:
        if raw.is_symlink() or not raw.is_file() or (not raw.stat().st_size and not (task_run and status == "INVALID")):
            raise ValueError("Candidate input must be a nonempty regular file")
        if task_run:
            from cryoxplorer.candidates import inspect_input

            info, error = inspect_input(raw, manifest["spec"], formula_dir.name)
            if error and status != "INVALID":
                raise ValueError(error)
            record.update(info)
            record["input_composition"] = info.get("composition")
            record["input_error"] = error
        data = raw.read_bytes()
        add("input", output / "generation" / f"{candidate_id}.cell", data)
    elif status != "GENERATION_FAILED":
        raise ValueError("A terminal candidate requires its initial structure")
    failed = status in {"NONCONVERGED", "INVALID"}
    result_dir = relaxation / "fail" if failed else relaxation
    if failed and raw is not None:
        add("failed_input", result_dir / f"{candidate_id}.cell", raw.read_bytes())
    if status == "INVALID" and failed_result is not None and failed_result.is_file():
        if failed_result.is_symlink():
            raise ValueError("Failed result cannot be a symlink")
        add("result", result_dir / f"{candidate_id}.res", failed_result.read_bytes())
    if result is not None:
        if result.is_symlink():
            raise ValueError("Result cannot be a symlink")
        parsed = parse_res(result, candidate_id)
        if status in {"CONVERGED", "NONCONVERGED"} and parsed["converged"] != (status == "CONVERGED"):
            raise ValueError("Candidate status disagrees with explicit convergence")
        if task_run and parsed["composition"] != record.get("input_composition"):
            raise ValueError("Relaxation changed candidate composition or atom count")
        record.update(parsed)
        add("result", result_dir / f"{candidate_id}.res", result.read_bytes())
        for suffix in (".extxyz", ".traj") if keep_trajectory else ():
            source = result.with_suffix(suffix)
            if source.is_file() and not source.is_symlink():
                add(suffix[1:], result_dir / f"{candidate_id}{suffix}", source.read_bytes())
    if status in {"CONVERGED", "NONCONVERGED"} and result is None:
        raise ValueError("Convergence status requires a verified RES")
    intent_path = target.with_name("." + target.name + ".pending")
    intent = {
        "candidate_id": candidate_id,
        "status": status,
        "artifacts": {name: hashlib.sha256(data).hexdigest() for name, data in artifacts.items()},
    }
    if task_run:
        intent.update(task_id=formula_dir.name, run_id=manifest["run_id"], config_hash=manifest["config_hash"])
    lock = output.parent / ".workflow" / ".locks" / f"{output.name}.publish.lock"
    if any(path.is_symlink() for path in (lock, *lock.parents)):
        raise ValueError("Publication lock cannot contain a symlink")
    with file_lock(lock):
        pending = json.loads(intent_path.read_text()) if intent_path.exists() else None
        if pending is not None and pending != intent:
            raise ValueError("Interrupted candidate publication disagrees with its durable intent")
        manifest = read_run(formula_dir.parent)
        library = manifest["spec"].get("libraries", {}).get(formula_dir.name, [])
        source = library[attempt - 1] if attempt <= len(library) else None
        for relative, data in artifacts.items():
            path = artifact_path(formula_dir, relative)
            # Explicit replay may reuse the same frozen library, without rewriting its input.
            reuse = (
                source is not None
                and Path(source["path"]) == output / "generation" / f"{candidate_id}.cell"
                and relative.startswith("generation/")
            )
            if path.exists():
                if (pending is None and not reuse) or digest(path) != intent["artifacts"][relative]:
                    raise FileExistsError(f"Refusing to overwrite existing structure: {path}")
        write_json(intent_path, intent)
        for relative, data in artifacts.items():
            path = artifact_path(formula_dir, relative)
            if not path.exists():
                atomic_bytes(path, data)
        write_json(target, record)
        intent_path.unlink(missing_ok=True)
    return record


def validate_commit(formula_dir: Path, record: dict, *, manifest: dict | None = None) -> None:
    """Validate every committed artifact; callers may reuse a manifest already verified by read_run."""
    manifest = read_run(formula_dir.parent) if manifest is None else manifest
    candidate_id = component(record["candidate_id"])
    if (
        record.get("schema_version") != manifest["schema_version"]
        or record["status"] not in TERMINAL
        or not isinstance(record["attempt"], int)
        or record["attempt"] < 1
    ):
        raise ValueError("Invalid candidate commit")
    output, relaxation = formula_paths(formula_dir, manifest=manifest)
    expected_result = relaxation / ("fail" if record["status"] in {"NONCONVERGED", "INVALID"} else "")
    expected = {
        "input": output / "generation" / f"{candidate_id}.cell",
        "failed_input": relaxation / "fail" / f"{candidate_id}.cell",
        "result": expected_result / f"{candidate_id}.res",
        "extxyz": expected_result / f"{candidate_id}.extxyz",
        "traj": expected_result / f"{candidate_id}.traj",
    }
    for key in ("input", "failed_input", "result", "extxyz", "traj"):
        if key + "_sha256" in record:
            path = artifact_path(formula_dir, record[key + "_path"], manifest=manifest)
            if path != expected[key]:
                raise ValueError("Candidate artifact path disagrees with its identity")
            if digest(path) != record[key + "_sha256"]:
                raise ValueError(f"Committed artifact hash mismatch: {path}")
    if record["status"] != "GENERATION_FAILED" and "input_sha256" not in record:
        raise ValueError("Candidate commit lacks its input hash")
    if manifest["schema_version"] == TASK_SCHEMA:
        from cryoxplorer.candidates import inspect_input

        request = manifest["spec"]["tasks"][formula_dir.name]
        if (
            record.get("task_id") != formula_dir.name
            or record.get("run_id") != manifest["run_id"]
            or record.get("task_config_hash") != hashlib.sha256(canonical(request).encode()).hexdigest()
            or record.get("generator") != request["generator"]
            or record.get("generation_mode") != request["generation_mode"]
            or record.get("generator_assets") != manifest["spec"]["generator_assets"]
        ):
            raise ValueError("Candidate task/resource identity mismatch")
        if "input_path" in record:
            info, error = inspect_input(
                artifact_path(formula_dir, record["input_path"], manifest=manifest), manifest["spec"], formula_dir.name
            )
            if (
                (error and record["status"] != "INVALID")
                or info.get("composition") != record.get("input_composition")
                or error != record.get("input_error", "")
            ):
                raise ValueError("Candidate composition/validation disagrees with input")
            if info and any(record.get(k) != value for k, value in info.items()):
                raise ValueError("Candidate metadata disagrees with actual structure")
    if record["status"] in {"CONVERGED", "NONCONVERGED"}:
        parsed = parse_res(artifact_path(formula_dir, record["result_path"], manifest=manifest), candidate_id)
        if parsed["converged"] != (record["status"] == "CONVERGED"):
            raise ValueError("Candidate status disagrees with RES")
        if any(parsed[key] != record.get(key) for key in ("energy_ev", "atom_count", "composition")):
            raise ValueError("Candidate metadata disagrees with RES")
        if "result_sha256" not in record:
            raise ValueError("Candidate commit lacks its result hash")


def candidate_records(formula_dir: Path, *, verify: bool = True) -> list[dict]:
    records = []
    for path in sorted((formula_dir / "records").glob("a*.json")):
        if path.is_symlink():
            raise ValueError("Candidate commit cannot be a symlink")
        record = json.loads(path.read_text())
        if path != commit_path(formula_dir, record["attempt"]):
            raise ValueError("Candidate commit filename mismatch")
        if verify:
            validate_commit(formula_dir, record)
        records.append(record)
    if records and records[0]["schema_version"] == TASK_SCHEMA:
        if len({row["candidate_id"] for row in records}) != len(records):
            raise ValueError("Duplicate committed candidate identity")
    return records


def progress(formula_dir: Path, *, verify: bool = True) -> dict:
    records = candidate_records(formula_dir, verify=verify)
    attempts = [record["attempt"] for record in records]
    counts = Counter(record["status"] for record in records)
    return {
        "attempted": len(records),
        "converged": counts["CONVERGED"],
        "failed": sum(counts[key] for key in ("NONCONVERGED", "INVALID", "GENERATION_FAILED")),
        "generated": counts["GENERATED"],
        "next_attempt": max(attempts, default=0) + 1,
        "statuses": dict(counts),
        "cpu_seconds": sum(row.get("cpu_seconds", 0) for row in records),
        "ap_seconds": sum(row.get("elapsed_seconds", 0) for row in records),
        "updated_at": now(),
    }


def checkpoint(
    formula_dir: Path,
    counters: dict,
    status: str,
    reason: str = "",
    *,
    activity=None,
    cache_only=False,
) -> dict:
    record = {**counters, "status": status, "reason": reason, "updated_at": now()}
    # Optional activity is UI-only: never copy it into result summaries or authoritative records.
    write_json(formula_dir / "progress.json", {**record, **({"activity": activity} if activity else {})})
    if cache_only:
        return record
    manifest = read_run(formula_dir.parent)
    if manifest["spec"].get("mode") != "generate":
        output, relaxation = formula_paths(formula_dir)
        artifact_path(formula_dir, (relaxation / "summary.json").relative_to(output).as_posix())
        summary = {
            **record,
            identity_field(manifest["spec"]): formula_dir.name,
            "run_id": manifest["run_id"],
            "backend": manifest["spec"]["relaxation"]["backend"],
            "input_count": record.get("attempted", 0) - record.get("statuses", {}).get("GENERATION_FAILED", 0),
            "output_count": record.get("converged", 0),
            "failed_count": record.get("failed", 0),
            "converged_count": record.get("converged", 0),
            "target_successes": manifest["spec"].get("target_successes"),
            "goal_reached": reason == "target_reached",
        }
        write_json(
            relaxation / "run.json", {**summary, "config": manifest["spec"], "control_run": str(formula_dir.parent)}
        )
        write_json(relaxation / "summary.json", summary)
        if status != "RUNNING":
            artifact_path(formula_dir, (relaxation / "packed.res").relative_to(output).as_posix())
            rows = candidate_records(formula_dir, verify=False)
            atomic_bytes(
                relaxation / "packed.res",
                b"".join(
                    artifact_path(formula_dir, row["result_path"]).read_bytes()
                    for row in rows
                    if row["status"] == "CONVERGED"
                ),
            )
    return record


def cached_progress(formula_dir: Path) -> dict:
    try:
        record = json.loads((formula_dir / "progress.json").read_text())
        if not isinstance(record, dict):
            raise ValueError("Invalid progress cache")
        return record
    except (OSError, ValueError):
        return {"status": "PENDING", "attempted": 0, "converged": 0, "failed": 0}
