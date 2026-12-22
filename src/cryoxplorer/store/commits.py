"""Immutable candidate commits and their artifact-level validation."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from cryoxplorer.identity import TASK_SCHEMAS
from cryoxplorer.paths import contains_symlink
from cryoxplorer.store.common import atomic_bytes, canonical, component, digest, now, write_json
from cryoxplorer.store.manifest import RunSnapshot, artifact_path, candidate_paths, commit_path, formula_paths, read_run

TERMINAL = {"CONVERGED", "NONCONVERGED", "INVALID", "GENERATION_FAILED", "GENERATED"}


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


def _check_attempt(manifest: dict, formula: str, attempt: int, status: str) -> None:
    """An automatic record must belong to the frozen attempt range of this system."""
    spec = manifest["spec"]
    if "optimization" in spec:
        total = spec["optimization"]["systems"][spec["formulas"].index(formula)]["count"]
        if attempt > total:
            raise ValueError("Candidate attempt outside the automatic execution plan")
        if status == "GENERATED":
            raise ValueError("Automatic search requires a relaxation outcome")
        if spec["mode"] == "replay" and status == "GENERATION_FAILED":
            raise ValueError("A frozen replay cannot fail generation")


def check_replay_input(spec: dict, formula: str, attempt: int, native: str, checksum: str | None) -> None:
    """Match both the frozen name and content, even for repeated copies of the same structure."""
    if "optimization" in spec and spec["mode"] == "replay":
        library = spec["libraries"][formula]
        if not 1 <= attempt <= len(library):
            raise ValueError("Candidate outside the frozen replay library")
        source = library[attempt - 1]
        if native != Path(source["path"]).stem or checksum != source["sha256"]:
            raise ValueError("Candidate does not match its frozen replay input")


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
    snapshot: RunSnapshot | None = None,
) -> dict:
    """Keep native filenames; a durable intent makes interrupted publication safely resumable."""
    from cryoxplorer.locking import file_lock

    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1 or status not in TERMINAL:
        raise ValueError("Invalid candidate attempt or status")
    for path in (formula_dir, formula_dir / "records"):
        if path.is_symlink():
            raise ValueError("Candidate store directories cannot be symlinks")
    load = snapshot.read if snapshot is not None else read_run
    manifest = load(formula_dir.parent)
    _check_attempt(manifest, formula_dir.name, attempt, status)
    automatic = "optimization" in manifest["spec"]
    task_run = manifest["schema_version"] in TASK_SCHEMAS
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
    if (task_run or automatic) and any(key in reserved or key.endswith(("_path", "_sha256")) for key in metadata or {}):
        raise ValueError("Candidate metadata cannot declare reserved identity/composition fields")
    target = commit_path(formula_dir, attempt)
    if target.is_symlink():
        raise ValueError("Candidate commit cannot be a symlink")
    if target.exists():
        stored = json.loads(target.read_text())
        validate_commit(formula_dir, stored, manifest=manifest)
        if (task_run or automatic) and (
            stored["status"] != status
            or stored["attempt"] != attempt
            or (raw is not None and digest(raw) != stored.get("input_sha256"))
            or (result is not None and digest(result) != stored.get("result_sha256"))
            or ((metadata or {}).get("native_id") not in (None, stored["candidate_id"]))
        ):
            raise ValueError("Duplicate candidate submission disagrees with committed identity")
        return stored
    candidate_id = component((metadata or {}).get("native_id") or (raw.stem if raw else f"attempt-{attempt}"))
    output, relaxation = formula_paths(formula_dir, manifest=manifest)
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
        artifact_path(formula_dir, relative, manifest=manifest)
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
    elif status != "GENERATION_FAILED":
        raise ValueError("A terminal candidate requires its initial structure")
    generation, relaxation = candidate_paths(output, relaxation, record)
    if raw is not None:
        add("input", generation / f"{candidate_id}.cell", raw.read_bytes())
    check_replay_input(manifest["spec"], formula_dir.name, attempt, candidate_id, record.get("input_sha256"))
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
    if contains_symlink(lock, intent_path):
        raise ValueError("Publication lock or intent cannot contain a symlink")
    with file_lock(lock):
        if target.exists():
            raise FileExistsError("Another process already committed this attempt")
        pending = json.loads(intent_path.read_text()) if intent_path.exists() else None
        if pending is not None and pending != intent:
            raise ValueError("Interrupted candidate publication disagrees with its durable intent")
        current = load(formula_dir.parent)
        if current["config_hash"] != manifest["config_hash"] or current["run_id"] != manifest["run_id"]:
            raise ValueError("Run changed during candidate publication")
        library = manifest["spec"].get("libraries", {}).get(formula_dir.name, [])
        source = library[attempt - 1] if attempt <= len(library) else None
        for relative, data in artifacts.items():
            path = artifact_path(formula_dir, relative, manifest=manifest)
            # Explicit replay may reuse the same frozen library, without rewriting its input.
            reuse = (
                source is not None
                and Path(source["path"]) == generation / f"{candidate_id}.cell"
                and relative == record.get("input_path")
            )
            if path.exists():
                if (pending is None and not reuse) or digest(path) != intent["artifacts"][relative]:
                    raise FileExistsError(f"Refusing to overwrite existing structure: {path}")
        publish = {"exclusive": True} if automatic else {}
        if pending is None:
            write_json(intent_path, intent, **publish)
        for relative, data in artifacts.items():
            path = artifact_path(formula_dir, relative, manifest=manifest)
            if not path.exists():
                atomic_bytes(path, data, **publish)
        if automatic:
            record["committed_at"] = now()
        write_json(target, record, **publish)
        intent_path.unlink(missing_ok=True)
    return record


def validate_commit(formula_dir: Path, record: dict, *, manifest: dict | None = None) -> None:
    """Validate every committed artifact; callers may reuse a manifest already verified by read_run."""
    manifest = read_run(formula_dir.parent) if manifest is None else manifest
    candidate_id = component(record["candidate_id"])
    if (
        record.get("schema_version") != manifest["schema_version"]
        or record["status"] not in TERMINAL
        or type(record["attempt"]) is not int
        or record["attempt"] < 1
    ):
        raise ValueError("Invalid candidate commit")
    _check_attempt(manifest, formula_dir.name, record["attempt"], record["status"])
    check_replay_input(manifest["spec"], formula_dir.name, record["attempt"], candidate_id, record.get("input_sha256"))
    output, relaxation = formula_paths(formula_dir, manifest=manifest)
    generation, relaxation = candidate_paths(output, relaxation, record)
    expected_result = relaxation / ("fail" if record["status"] in {"NONCONVERGED", "INVALID"} else "")
    expected = {
        "input": generation / f"{candidate_id}.cell",
        "failed_input": relaxation / "fail" / f"{candidate_id}.cell",
        "result": expected_result / f"{candidate_id}.res",
        "extxyz": expected_result / f"{candidate_id}.extxyz",
        "traj": expected_result / f"{candidate_id}.traj",
    }
    for key in ("input", "failed_input", "result", "extxyz", "traj"):
        if (key + "_path" in record) != (key + "_sha256" in record):
            raise ValueError("Candidate artifact path and hash must be recorded together")
        if key + "_sha256" in record:
            path = artifact_path(formula_dir, record[key + "_path"], manifest=manifest)
            if path != expected[key]:
                raise ValueError("Candidate artifact path disagrees with its identity")
            if digest(path) != record[key + "_sha256"]:
                raise ValueError(f"Committed artifact hash mismatch: {path}")
    if record["status"] != "GENERATION_FAILED" and "input_sha256" not in record:
        raise ValueError("Candidate commit lacks its input hash")
    if manifest["schema_version"] in TASK_SCHEMAS:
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
                or (
                    manifest["spec"].get("output_layout") == "composition"
                    and info.get("reduced_formula") != record.get("reduced_formula")
                )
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


def iter_candidates(formula_dir: Path, *, verify: bool = True) -> Iterator[dict]:
    """Yield terminal records in attempt order without buffering all results."""
    manifest = None
    task_ids = set()
    for path in sorted((formula_dir / "records").glob("a*.json")):
        if path.is_symlink():
            raise ValueError("Candidate commit cannot be a symlink")
        record = json.loads(path.read_text())
        if path != commit_path(formula_dir, record["attempt"]):
            raise ValueError("Candidate commit filename mismatch")
        if verify:
            if manifest is None:
                manifest = read_run(formula_dir.parent)
            validate_commit(formula_dir, record, manifest=manifest)
        if record["schema_version"] in TASK_SCHEMAS:
            if record["candidate_id"] in task_ids:
                raise ValueError("Duplicate committed candidate identity")
            task_ids.add(record["candidate_id"])
        yield record


def candidate_records(formula_dir: Path, *, verify: bool = True) -> list[dict]:
    """Read immutable candidates and verify their artifacts against one run snapshot."""
    return list(iter_candidates(formula_dir, verify=verify))
