"""Match relaxed AIRSS structures against benchmark reference structures."""

from __future__ import annotations

import csv
import filecmp
import re
from collections.abc import Iterable
import shutil
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from pymatgen.analysis.structure_matcher import StructureMatcher
from pymatgen.core import Element, Lattice, Structure

from airss_benchmark.evaluation.selection import (
    DEFAULT_BACKEND, DEFAULT_STRUCTURES_ROOT, RankedStructure, select_lowest_energy_structures,
)


MATCH_FIELDS = (
    "formula", "candidate_id", "reference_path", "candidate_path", "is_match", "rms_distance", "max_distance",
    "enthalpy_per_atom_ev", "reason", "saved_candidate_path",
)
MISSING_REFERENCE_VALUES = frozenset(("", "无", "none", "null", "nan"))


@dataclass(frozen=True)
class StructureMatchConfig:
    """Tolerances used by :class:`pymatgen.analysis.structure_matcher.StructureMatcher`."""

    ltol: float = 0.2
    stol: float = 0.3
    angle_tolerance: float = 5.0
    primitive_cell: bool = True
    scale: bool = True
    attempt_supercell: bool = True

    def __post_init__(self) -> None:
        if self.ltol <= 0 or self.stol <= 0 or self.angle_tolerance <= 0:
            raise ValueError("ltol、stol 和 angle_tolerance 必须大于 0。")

    def matcher(self) -> StructureMatcher:
        return StructureMatcher(
            ltol=self.ltol, stol=self.stol, angle_tol=self.angle_tolerance,
            primitive_cell=self.primitive_cell, scale=self.scale, attempt_supercell=self.attempt_supercell
        )


@dataclass(frozen=True)
class StructureMatch:
    """One candidate/reference comparison with reproducible matching evidence."""

    formula: str
    candidate_id: str
    reference_path: Path | None
    candidate_path: Path | None
    is_match: bool
    rms_distance: float | None
    max_distance: float | None
    enthalpy_per_atom_ev: float | None = None
    reason: str | None = None
    saved_candidate_path: Path | None = None

    def to_dict(self) -> dict[str, object]:
        """Return a CSV/JSON-safe representation."""
        record = asdict(self)
        record["reference_path"] = str(self.reference_path) if self.reference_path else ""
        record["candidate_path"] = str(self.candidate_path) if self.candidate_path else ""
        record["saved_candidate_path"] = str(self.saved_candidate_path) if self.saved_candidate_path else ""
        return record


def load_structure(path: Path) -> Structure:
    """Load a CIF or AIRSS RES structure.

    AIRSS extends ``CELL`` and ``SFAC`` lines with stresses and moments, which the Pymatgen RES reader rejects.
    The local parser deliberately consumes only crystallographic fields needed for structural matching.
    """
    path = path.expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"找不到结构文件：{path}")
    if path.suffix.lower() == ".res":
        return _read_airss_res(path)
    try:
        return Structure.from_file(path)
    except Exception as error:  # Pymatgen raises several format-specific error types.
        raise ValueError(f"无法读取结构文件：{path}: {error}") from error


def match_structures(
    reference: Structure | Path, candidate: Structure | Path, config: StructureMatchConfig | None = None
) -> tuple[bool, float | None, float | None, str | None]:
    """Return equivalence and RMS displacement for two periodic structures.

    Composition is checked first using reduced formulae. This preserves chemical species labels and avoids anonymous
    matching of chemically distinct structures. ``rms_distance`` and ``max_distance`` are fractional values returned
    by Pymatgen after lattice normalization.
    """
    reference_structure = load_structure(reference) if isinstance(reference, Path) else reference
    candidate_structure = load_structure(candidate) if isinstance(candidate, Path) else candidate
    matcher = (config or StructureMatchConfig()).matcher()
    return _match_loaded_structures(reference_structure, candidate_structure, matcher)


def _match_loaded_structures(
    reference: Structure, candidate: Structure, matcher: StructureMatcher
) -> tuple[bool, float | None, float | None, str | None]:
    if reference.composition.reduced_composition != candidate.composition.reduced_composition:
        return False, None, None, "reduced compositions differ"
    distances = matcher.get_rms_dist(reference, candidate)
    if distances is None:
        return False, None, None, "StructureMatcher tolerances were not satisfied"
    return True, float(distances[0]), float(distances[1]), None


def match_ranked_structures(
    formula: str, reference_path: Path, ranked_structures: Iterable[RankedStructure],
    config: StructureMatchConfig | None = None
) -> list[StructureMatch]:
    """Match pre-ranked relaxed candidates for one formula against a reference CIF."""
    reference_path = reference_path.expanduser().resolve()
    reference = load_structure(reference_path)
    matcher = (config or StructureMatchConfig()).matcher()
    results = []
    for ranked in ranked_structures:
        try:
            candidate = load_structure(ranked.result_path)
            is_match, rms_distance, max_distance, reason = _match_loaded_structures(reference, candidate, matcher)
        except (OSError, ValueError) as error:
            is_match, rms_distance, max_distance, reason = False, None, None, str(error)
        results.append(StructureMatch(
            formula=formula, candidate_id=ranked.candidate_id, reference_path=reference_path,
            candidate_path=ranked.result_path, is_match=is_match, rms_distance=rms_distance,
            max_distance=max_distance, enthalpy_per_atom_ev=ranked.enthalpy_per_atom_ev, reason=reason
        ))
    return results


def match_lowest_energy_structures(
    formula: str, reference_path: Path, n: int = 1, structures_root: Path = DEFAULT_STRUCTURES_ROOT,
    backend: str = DEFAULT_BACKEND, run_id: str | None = None, config: StructureMatchConfig | None = None
) -> list[StructureMatch]:
    """Select the lowest-energy relaxed candidates, then compare each one to ``reference_path``."""
    ranked = select_lowest_energy_structures(formula, n, structures_root, backend, run_id)
    return match_ranked_structures(formula, reference_path, ranked, config)


def match_benchmark_csv(
    csv_path: Path, structures_root: Path, n: int = 1, backend: str = DEFAULT_BACKEND, run_id: str | None = None,
    config: StructureMatchConfig | None = None
) -> list[StructureMatch]:
    """Match the top ``n`` relaxed candidates for every formula in a benchmark CSV.

    A missing or incomplete relaxation run becomes one non-matching result with its failure reason, allowing a full
    benchmark report rather than aborting at the first unavailable system.
    """
    csv_path = csv_path.expanduser().resolve()
    if n < 1:
        raise ValueError("n 必须大于 0。")
    try:
        with csv_path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            required_fields = {"formula", "reference_cif"}
            missing_fields = required_fields - set(reader.fieldnames or ())
            if missing_fields:
                raise ValueError(f"benchmark CSV 缺少列：{', '.join(sorted(missing_fields))}")
            rows = list(reader)
    except OSError as error:
        raise FileNotFoundError(f"无法读取 benchmark CSV：{csv_path}") from error
    if not rows:
        raise ValueError("benchmark CSV 没有数据行。")
    results = []
    for row in rows:
        formula = (row.get("formula") or "").strip()
        reference_text = (row.get("reference_cif") or "").strip()
        reference_missing = reference_text.casefold() in MISSING_REFERENCE_VALUES
        if not formula:
            reference_path = None if reference_missing else _resolve_reference_path(reference_text, csv_path.parent)
            results.append(_failed_system_match(formula, reference_path, "benchmark CSV 的 formula 为空"))
            continue
        if reference_missing:
            results.append(_failed_system_match(formula, None, "benchmark CSV 的 reference_cif 为空"))
            continue
        reference_path = _resolve_reference_path(reference_text, csv_path.parent)
        try:
            results.extend(match_lowest_energy_structures(
                formula, reference_path, n, structures_root, backend, run_id, config
            ))
        except (FileNotFoundError, RuntimeError, ValueError) as error:
            results.append(_failed_system_match(formula, reference_path, str(error)))
    return results


def _failed_system_match(formula: str, reference_path: Path | None, reason: str) -> StructureMatch:
    return StructureMatch(
        formula=formula, candidate_id="", reference_path=reference_path, candidate_path=None, is_match=False,
        rms_distance=None, max_distance=None, reason=reason
    )


def write_match_csv(results: Iterable[StructureMatch], output_path: Path) -> Path:
    """Write matching results as UTF-8 CSV and return the resolved output path."""
    output_path = output_path.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MATCH_FIELDS)
        writer.writeheader()
        writer.writerows(item.to_dict() for item in results)
    return output_path


def write_match_split_csv(
    results: Iterable[StructureMatch], success_path: Path, fail_path: Path
) -> tuple[Path, Path]:
    """Write Top-N groups to success/fail CSVs using the existing match results."""
    grouped: dict[tuple[str, Path | None], list[StructureMatch]] = {}
    for result in results:
        grouped.setdefault((result.formula, result.reference_path), []).append(result)

    classified: dict[str, list[tuple[StructureMatch, str]]] = {"success": [], "fail": []}
    for group in grouped.values():
        status = "success" if any(item.is_match for item in group) else "fail"
        classified[status].extend((item, status) for item in group)

    output_paths = {"success": success_path.expanduser().resolve(), "fail": fail_path.expanduser().resolve()}
    for status, output_path in output_paths.items():
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=(*MATCH_FIELDS, "status"))
            writer.writeheader()
            writer.writerows({**item.to_dict(), "status": row_status} for item, row_status in classified[status])
    return output_paths["success"], output_paths["fail"]


def save_matched_structures(results: Iterable[StructureMatch], output_dir: Path) -> list[StructureMatch]:
    """Copy successful candidate structures and attach their paths to the matching records."""
    output_dir = output_dir.expanduser().resolve()
    if output_dir.exists() and not output_dir.is_dir():
        raise NotADirectoryError(f"结构保存目标不是目录：{output_dir}")
    updated = []
    for result in results:
        if not result.is_match or result.candidate_path is None:
            updated.append(result)
            continue
        source = result.candidate_path.expanduser().resolve()
        if not source.is_file():
            raise FileNotFoundError(f"找不到匹配结构文件：{source}")
        formula = re.sub(r"[^A-Za-z0-9._-]+", "_", result.formula).strip("._-") or "unknown"
        target_dir = output_dir / formula
        target = target_dir / source.name
        if target.exists() and (not target.is_file() or not filecmp.cmp(source, target, shallow=False)):
            raise FileExistsError(f"保存目标已存在且内容不同：{target}")
        target_dir.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copy2(source, target)
        updated.append(replace(result, saved_candidate_path=target.resolve()))
    return updated


def _read_airss_res(path: Path) -> Structure:
    cell = None
    sfac: list[str] = []
    species, coordinates = [], []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        tokens = raw_line.split()
        if not tokens or tokens[0] in {"REM", "TITL", "LATT"}:
            continue
        if tokens[0] == "CELL":
            if len(tokens) < 8:
                raise ValueError(f"RES 的 CELL 行不完整：{path}")
            try:
                scale, *parameters = (float(value) for value in tokens[1:8])
            except ValueError as error:
                raise ValueError(f"RES 的 CELL 行包含非数值：{path}") from error
            cell = [scale * value for value in parameters[:3]] + parameters[3:]
        elif tokens[0] == "SFAC":
            sfac = _parse_sfac(tokens[1:])
            if not sfac:
                raise ValueError(f"RES 的 SFAC 行没有元素：{path}")
        elif tokens[0] == "END":
            break
        elif cell is not None and sfac:
            try:
                index = int(tokens[1]) - 1
                coordinates.append([float(value) for value in tokens[2:5]])
                species.append(sfac[index])
            except (IndexError, ValueError) as error:
                raise ValueError(f"RES 原子行无法解析：{path}: {raw_line}") from error
    if cell is None or not species:
        raise ValueError(f"RES 缺少 CELL 或原子坐标：{path}")
    return Structure(Lattice.from_parameters(*cell), species, coordinates, coords_are_cartesian=False)


def _parse_sfac(tokens: list[str]) -> list[str]:
    species = []
    for token in tokens:
        symbol = re.match(r"^[A-Z][a-z]?$", token)
        if symbol is None:
            break
        try:
            species.append(str(Element(token)))
        except ValueError:
            break
    return species


def _resolve_reference_path(value: str, csv_parent: Path) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else csv_parent / path
