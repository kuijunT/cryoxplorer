"""Verified source libraries for replay and subsequent relaxation stages."""

import json
import tempfile
from pathlib import Path

from cryoxplorer.agent.artifacts import _directory, _pick, verified
from cryoxplorer.agent.planning import fingerprint
from cryoxplorer.agent.resources import check_files, identifier
from cryoxplorer.inputs import read_inputs
from cryoxplorer.paths import contains_symlink
from cryoxplorer.store import artifact_path, component, digest, write_json


def _cell(structure) -> str:
    """Write Cartesian lattice vectors in Å and dimensionless fractional positions."""

    def triple(vector):
        return " ".join(f"{x:.17g}" for x in vector)

    lines = ["%BLOCK LATTICE_CART", *map(triple, structure.lattice.matrix)]
    lines.extend(["%ENDBLOCK LATTICE_CART", "%BLOCK POSITIONS_FRAC"])
    lines.extend(f"{site.specie.symbol} {triple(site.frac_coords)}" for site in structure)
    return "\n".join([*lines, "%ENDBLOCK POSITIONS_FRAC", ""])


def freeze(control: Path, root: Path, run: dict, items: list[dict]) -> dict:
    """Freeze one task and composition, using generated CELLs or converged RES structures."""
    from cryoxplorer.datasets.schema import normalize_formula
    from cryoxplorer.evaluation.matching import load_structure

    if not 1 <= len(items) <= 1000 or len({i["task"] for i in items}) != 1:
        raise ValueError("Select 1–1,000 candidates from one task")
    if len({i["attempt"] for i in items}) != len(items):
        raise ValueError("Repeated candidate in stage")
    parent = control / "stages"
    if contains_symlink(parent):
        raise ValueError("Unsafe stage directory")
    parent.mkdir(mode=0o700, exist_ok=True)
    formula = ""
    files = []
    initial = run["spec"]["mode"] == "generate"
    field = "input" if initial else "result"
    with tempfile.TemporaryDirectory(dir=parent) as temp:
        stage = Path(temp) / "library"
        for number, item in enumerate(items, 1):
            directory, row = _pick(root, run, item)
            if initial and row["status"] != "GENERATED":
                raise ValueError("Only successfully generated candidates can be replayed")
            if not initial and row["status"] != "CONVERGED":
                raise ValueError("Only converged results can seed a new relaxation stage")
            source_file = artifact_path(directory, row[field + "_path"], manifest=run)
            structure = load_structure(source_file)
            actual = component(normalize_formula(structure.composition.reduced_formula))
            if formula and actual != formula:
                raise ValueError("Select a single composition")
            formula = actual
            target = stage / formula / "generation" / f"stage-{number:06d}.cell"
            target.parent.mkdir(parents=True, exist_ok=True)
            if initial:
                target.write_bytes(source_file.read_bytes())
                if digest(target) != row["input_sha256"]:
                    raise ValueError("Generation input changed during replay preparation")
            else:
                target.write_text(_cell(structure), encoding="utf-8")
            files.append(
                {
                    "file": target.name,
                    "sha256": digest(target),
                    "candidate": row["candidate_id"],
                    field + "_sha256": row[field + "_sha256"],
                    "record_sha256": item["checksum"],
                }
            )
        source = {
            "source": control.name,
            "run_id": run["run_id"],
            "config_hash": run["config_hash"],
            "task": items[0]["task"],
            "formula": formula,
            "files": files,
        }
        uid = fingerprint(source)[:32]
        write_json(stage / "source.json", source)
        target = parent / uid
        if not target.exists():
            stage.rename(target)
        else:
            check_stage(control, run, uid, [formula])
    return {"stage": uid, "replay": control.name, "formula": formula, "count": len(files)}


def check_stage(control: Path, run: dict, stage: str, formulas: list[str]) -> Path:
    """Check the immutable stage identity and all CELL files before every new run."""
    path = control / "stages" / identifier(stage)
    check_files(path / "source.json")
    source = json.loads((path / "source.json").read_text())
    if (
        stage != fingerprint(source)[:32]
        or source["source"] != control.name
        or source["config_hash"] != run["config_hash"]
        or formulas != [source["formula"]]
    ):
        raise ValueError("Stage identity or composition mismatch")
    folder = path / component(source["formula"]) / "generation"
    expected = {item["file"]: item["sha256"] for item in source["files"]}
    _check_files(folder, expected)
    return path


def _check_files(folder: Path, expected: dict[str, str]):
    if not expected or contains_symlink(folder) or not folder.is_dir():
        raise ValueError("Missing or unsafe replay library")
    files = list(folder.glob("*.cell"))
    if len(files) != len(expected) or any(
        p.is_symlink() or not p.is_file() or p.name not in expected or digest(p) != expected[p.name] for p in files
    ):
        raise ValueError("Replay library has missing, altered or uncommitted structures")


def check_library(root: Path, run: dict, formulas: list[str]) -> Path:
    """Prevent unrelated or uncommitted files in a public output directory entering a replay."""
    if "tasks" in run["spec"]:
        raise ValueError("Select a fixed-composition source or freeze a selection in Analysis")
    names, _, _ = read_inputs(formulas)
    source = Path(run["spec"]["output_dir"])
    for key in names:
        directory = _directory(root, run, key)
        expected = {}
        for path in (directory / "records").glob("a*.json"):
            row, _ = verified(directory, run, int(path.stem[1:]))
            if "input_path" in row:
                expected[Path(row["input_path"]).name] = row["input_sha256"]
        _check_files(source / key / "generation", expected)
    return source
