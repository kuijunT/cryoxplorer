"""Verified, bounded reads of candidate records, crystal structures and calculation logs."""

import base64
import hashlib
import json
import math
import re
import time
from pathlib import Path

from cryoxplorer.agent.resources import check_files
from cryoxplorer.identity import execution_ids
from cryoxplorer.paths import contains_symlink
from cryoxplorer.store import artifact_path, commit_path, formula_paths, validate_commit

PAGE_SIZE = 512
LOG_BYTES = 64 * 1024
MAX_FRAMES = 5000


def _task_directory(root: Path, key: str) -> Path:
    directory = root / key
    if contains_symlink(directory / "records"):
        raise ValueError("Unsafe records directory")
    return directory


def _directory(root: Path, run: dict, key: str) -> Path:
    if key not in execution_ids(run["spec"]):
        raise ValueError("Unknown formula or task")
    return _task_directory(root, key)


def verified(directory: Path, run: dict, attempt: int, checksum: str | None = None) -> tuple[dict, str]:
    """Recheck both commit identity and the bytes of every referenced artifact."""
    if type(attempt) is not int or attempt < 1:
        raise ValueError("Invalid attempt")
    path = commit_path(directory, attempt)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or unsafe candidate record: {directory.name}/{attempt}")
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if checksum is not None and digest != checksum:
        raise ValueError("Candidate has changed since indexing. Rebuild the index.")
    row = json.loads(data)
    if row["attempt"] != attempt or type(row["attempt"]) is not int:
        raise ValueError("Candidate record filename mismatch")
    for key in ("input", "failed_input", "result", "traj", "extxyz"):
        if (key + "_path" in row) != (key + "_sha256" in row):
            raise ValueError("Incomplete candidate artifact identity")
        if key + "_path" in row:
            file = artifact_path(directory, row[key + "_path"], manifest=run)
            if not file.exists():
                raise FileNotFoundError(f"Candidate artifact unavailable: {file}")
            if not file.is_file():
                raise ValueError("Candidate artifact must be a regular file")
    validate_commit(directory, row, manifest=run)
    return row, digest


def _summary(key, row, checksum):
    """Group by actual reduced composition; RES energy_ev stores total enthalpy in eV."""
    from pymatgen.core import Composition

    enthalpy = None
    composition = row.get("reduced_formula") or key
    if row["status"] in {"CONVERGED", "NONCONVERGED"}:
        composition = Composition(row["composition"]).reduced_formula
        enthalpy = row["energy_ev"] / row["atom_count"]
    return {
        "task": key,
        "composition": composition,
        "attempt": row["attempt"],
        "candidate": row["candidate_id"],
        "status": row["status"],
        "reason": (row.get("reason") or row.get("input_error") or "")[:1024],
        "enthalpy": enthalpy,
        "atoms": row.get("atom_count"),
        "committed": row.get("committed_at"),
        "checksum": checksum,
        "trajectory": "traj_path" in row or "extxyz_path" in row,
        "initial": "input_path" in row,
        "result": "result_path" in row,
    }


def _attempts(directory: Path, last: int, later: set[int]) -> range | list[int]:
    """Check the acknowledged prefix and find any holes in a changed directory."""
    numbers = set()
    for path in (directory / "records").glob("a*.json"):
        if not re.fullmatch(r"a[0-9]{8,}\.json", path.name):
            raise ValueError("Malformed commit filename")
        number = int(path.stem[1:])
        if number < 1 or path != commit_path(directory, number):
            raise ValueError("Non-canonical commit filename")
        numbers.add(number)
    if sum(number <= last for number in numbers) != last or not later.issubset(numbers):
        raise ValueError(f"Candidate records disappeared for {directory.name}. Rebuild the index.")
    if len(numbers) == max(numbers, default=0):
        return range(last + 1, len(numbers) + 1)
    return sorted(number for number in numbers if number > last)


def records(root: Path, run: dict, cursor: dict) -> dict:
    """Return a page of new immutable commits, never walking an unchanged task twice."""
    rows = []
    cursor = dict(cursor)
    for key in execution_ids(run["spec"]):
        directory = _task_directory(root, key)
        folder = directory / "records"
        if not folder.exists():
            if key in cursor:
                raise ValueError(f"Missing records directory for {key}. Rebuild the index.")
            continue
        stamp = str(folder.stat().st_mtime_ns)
        prior = cursor.get(key, {})
        last = prior.get("attempt", 0)
        if prior.get("stamp") == stamp:
            continue
        # A later candidate can commit first when an interrupted batch has missing outputs.
        # Keep a contiguous watermark and only the sparse suffix until those holes are filled.
        later = set(prior.get("later", ()))
        # A large complete directory can span hundreds of pages. Reuse its checked
        # contiguous interval until its timestamp changes, still verifying each row.
        if prior.get("reading") == stamp:
            attempts = range(last + 1, prior["end"] + 1)
        else:
            attempts = _attempts(directory, last, later)
        for attempt in attempts:
            if attempt in later:
                continue
            if len(rows) >= PAGE_SIZE:
                cursor[key] = {"attempt": last, "later": sorted(later)}
                if isinstance(attempts, range):
                    cursor[key].update(reading=stamp, end=attempts.stop - 1)
                return {"rows": rows, "cursor": cursor, "more": True}
            try:
                row, digest = verified(directory, run, attempt)
            except FileNotFoundError:
                # NFS can expose an atomic commit before its artifacts on another mount.
                # Do not acknowledge it or spin in the background sync worker.
                if time.time() - commit_path(directory, attempt).stat().st_mtime > 60:
                    raise
                cursor[key] = {"attempt": last, "later": sorted(later)}
                return {"rows": rows, "cursor": cursor, "more": False, "retry": True}
            rows.append(_summary(key, row, digest))
            later.add(attempt)
            while last + 1 in later:
                last += 1
                later.remove(last)
        cursor[key] = {"attempt": last, "later": sorted(later), "stamp": stamp}
    return {"rows": rows, "cursor": cursor, "more": False}


def _pick(root, run, item):
    directory = _directory(root, run, item["task"])
    row, _ = verified(directory, run, item["attempt"], item["checksum"])
    return directory, row


def _geometry(structure):
    """Lattice vectors are rows in angstrom. Fractional positions are wrapped into one cell."""
    return {
        "lattice": structure.lattice.matrix.tolist(),
        "positions": (structure.frac_coords % 1).tolist(),
        "elements": [site.specie.symbol for site in structure],
        "volume": structure.volume,
    }


def _frames(directory: Path, run: dict, row: dict, indices: slice):
    from ase.io import iread

    key = "traj_path" if "traj_path" in row else "extxyz_path"
    if key not in row:
        raise ValueError("No retained trajectory for this candidate")
    path = artifact_path(directory, row[key], manifest=run)
    return iread(path, index=indices, format=path.suffix[1:])


def trajectory(root: Path, run: dict, pick: dict) -> dict:
    """Summarize stored ASE properties without running a calculator or interpolating missing values."""
    import numpy as np

    directory, row = _pick(root, run, pick)
    points = []
    for atoms in _frames(directory, run, row, slice(0, MAX_FRAMES + 1)):
        if len(points) == MAX_FRAMES:
            return {"points": points, "truncated": True}
        if not len(atoms) or len(atoms) != row.get("atom_count"):
            raise ValueError("Trajectory atom count does not match the result")
        results = getattr(atoms.calc, "results", {})
        forces = results.get("forces")
        if forces is not None and np.shape(forces) != (len(atoms), 3):
            raise ValueError("Unexpected shape for trajectory forces")
        energy = results.get("energy")
        point = {
            "energy": float(energy) / len(atoms) if energy is not None else None,
            "fmax": float(np.linalg.norm(forces, axis=1).max()) if forces is not None else None,
            "volume": float(atoms.get_volume()),
        }
        if not all(v is None or math.isfinite(v) for v in point.values()) or point["volume"] <= 0:
            raise ValueError("Invalid trajectory data")
        points.append(point)
    if not points:
        raise ValueError("No readable trajectory frames")
    return {"points": points, "truncated": False}


def structure(root: Path, run: dict, pick: dict, frame: int | None = None):
    """Load only the chosen candidate, optionally reading a single retained relaxation frame."""
    from cryoxplorer.evaluation.matching import load_structure

    directory, row = _pick(root, run, pick)
    if frame is not None:
        from pymatgen.io.ase import AseAtomsAdaptor

        if type(frame) is not int or not 0 <= frame < MAX_FRAMES:
            raise ValueError("Select an available trajectory and a non-negative frame")
        atoms = next(_frames(directory, run, row, slice(frame, frame + 1)), None)
        if atoms is None:
            raise ValueError("End of trajectory")
        geometry = AseAtomsAdaptor.get_structure(atoms)  # type: ignore[arg-type]
        return {"frame": frame, "initial": _geometry(geometry)}
    answer = {}
    for label, key in (("initial", "input_path"), ("relaxed", "result_path")):
        if key in row and (label == "initial" or row["status"] in {"CONVERGED", "NONCONVERGED"}):
            answer[label] = _geometry(load_structure(artifact_path(directory, row[key], manifest=run)))
    if not answer:
        raise ValueError("No viewable structure for this attempt")
    return answer


def export_rows(root: Path, run: dict, items: list[dict], formats: list[str]):
    """Return a bounded set of verified structures. The client assembles the archive."""
    from cryoxplorer.evaluation.matching import load_structure

    if not 1 <= len(items) <= 32 or set(formats) - {"csv", "cell", "res", "cif"}:
        raise ValueError("Invalid export page or format")
    output = []
    for pick in items:
        directory, row = _pick(root, run, pick)
        files = {}
        for kind, field in (("cell", "input_path"), ("res", "result_path")):
            if kind in formats and field in row:
                path = artifact_path(directory, row[field], manifest=run)
                files[kind] = base64.b64encode(path.read_bytes()).decode("ascii")
        if "cif" in formats:
            field = "result_path" if row["status"] in {"CONVERGED", "NONCONVERGED"} else "input_path"
            if field in row:
                source = artifact_path(directory, row[field], manifest=run)
                files["cif"] = base64.b64encode(load_structure(source).to(fmt="cif").encode()).decode("ascii")
        output.append({"files": files, "row": _summary(directory.name, row, pick["checksum"])})
    return output


def compare(root: Path, run: dict, items: list[dict], reference: Path | None):
    """Compare selected converged structures against a registered CIF or first matching representative."""
    from cryoxplorer.evaluation.matching import StructureMatchConfig, load_structure

    if not 1 <= len(items) <= 50:
        raise ValueError("Choose 1–50 candidates")
    matcher = StructureMatchConfig().matcher()
    representatives = [load_structure(reference)] if reference else []
    groups = []
    for item in items:
        directory, row = _pick(root, run, item)
        if row["status"] != "CONVERGED":
            raise ValueError("Only converged results can be compared")
        result = load_structure(artifact_path(directory, row["result_path"], manifest=run))
        match = next((i for i, other in enumerate(representatives) if matcher.fit(result, other)), None)
        if match is None and reference is None:
            match = len(representatives)
            representatives.append(result)
        groups.append(match)
    return groups


def logs(root: Path, run: dict, control: Path, task: str, kind: str, offset: int | None = None) -> dict:
    """Tail an allowlisted log by byte position, handling truncation and UTF-8 boundaries."""
    directory = _directory(root, run, task)
    files = {
        "ap": formula_paths(directory, manifest=run)[1] / "ap.log",
        "generation": directory / "generation.log",
        "worker": directory / "worker.log",
        "events": control / "events.jsonl",
        "manager": control / "manager.log",
    }
    if kind == "slurm":
        index = execution_ids(run["spec"]).index(task)
        sequence = -1
        for file in sorted((root / "submissions").glob("*.json")):
            check_files(file)
            submission = json.loads(file.read_text())
            job = submission["job_id"]
            if index in submission["indices"] and re.fullmatch(r"[0-9]+", job):
                if "slurm" not in files or submission["sequence"] > sequence:
                    files["slurm"] = root / f"slurm-{job}_{index - submission['offset']}.log"
                    sequence = submission["sequence"]
        if "slurm" not in files:
            return {"offset": 0, "text": "", "reset": True}
    if kind not in files or contains_symlink(files[kind]):
        raise ValueError("Unknown or unsafe log")
    path = files[kind]
    if not path.is_file():
        return {"offset": 0, "text": "", "reset": True}
    size = path.stat().st_size
    reset = offset is None or offset > size
    start = max(0, size - LOG_BYTES) if reset or offset is None else offset
    if type(start) is not int or start < 0:
        raise ValueError("Invalid log offset")
    with path.open("rb") as stream:
        stream.seek(start)
        data = stream.read(LOG_BYTES)
    if start + len(data) < size:
        import codecs

        _, consumed = codecs.utf_8_decode(data, "replace", False)
        data = data[:consumed]
    return {"offset": start + len(data), "text": data.decode(errors="replace"), "reset": reset}
