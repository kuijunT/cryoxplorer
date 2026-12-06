"""Match committed generation and converged relaxation structures against offline references."""

from __future__ import annotations

import csv
import filecmp
import json
import math
import re
import shutil
from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from pymatgen.analysis.structure_matcher import StructureMatcher
from pymatgen.core import Element, Lattice, Structure

from cryoxplorer.datasets.schema import normalize_formula
from cryoxplorer.evaluation.selection import (
    RankedStructure,
    select_lowest_energy_structures,
)
from cryoxplorer.records import artifact_path, commit_path, read_run, validate_commit

MATCH_FIELDS = (
    "formula",
    "candidate_id",
    "stage",
    "reference_path",
    "candidate_path",
    "is_match",
    "rms_distance",
    "max_distance",
    "enthalpy_per_atom_ev",
    "relax_status",
    "evaluation",
    "reason",
    "saved_candidate_path",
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
            ltol=self.ltol,
            stol=self.stol,
            angle_tol=self.angle_tolerance,
            primitive_cell=self.primitive_cell,
            scale=self.scale,
            attempt_supercell=self.attempt_supercell,
        )


@dataclass(frozen=True)
class StructureMatch:
    """One candidate/reference comparison with reproducible matching evidence."""

    formula: str
    candidate_id: str
    reference_path: Path | None
    candidate_path: Path | None
    is_match: bool | None
    rms_distance: float | None
    max_distance: float | None
    enthalpy_per_atom_ev: float | None = None
    reason: str | None = None
    saved_candidate_path: Path | None = None
    stage: str = "relax"
    relax_status: str | None = None
    evaluation: str = "evaluated"
    task_id: str | None = None

    def to_dict(self) -> dict[str, object]:
        """Return a CSV/JSON-safe representation."""
        record = asdict(self)
        if self.task_id is None:
            record.pop("task_id")
        record["reference_path"] = str(self.reference_path) if self.reference_path else ""
        record["candidate_path"] = str(self.candidate_path) if self.candidate_path else ""
        record["saved_candidate_path"] = str(self.saved_candidate_path) if self.saved_candidate_path else ""
        return record


def load_structure(path: Path) -> Structure:
    """Load a CIF, CASTEP CELL or AIRSS RES structure.

    AIRSS extends ``CELL`` and ``SFAC`` lines with stresses and moments, which the Pymatgen RES reader rejects.
    The local parser deliberately consumes only crystallographic fields needed for structural matching.
    """
    path = path.expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"找不到结构文件：{path}")
    if path.suffix.lower() == ".res":
        return _read_airss_res(path)
    try:
        if path.suffix.lower() == ".cell":
            from ase.io import read
            from pymatgen.io.ase import AseAtomsAdaptor

            # Offline geometry parsing: never discover CASTEP keywords or start CASTEP.
            return AseAtomsAdaptor.get_structure(
                read(path, format="castep-cell", calculator_args={"keyword_tolerance": 3})
            )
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
    formula: str,
    reference_path: Path,
    ranked_structures: Iterable[RankedStructure],
    config: StructureMatchConfig | None = None,
) -> list[StructureMatch]:
    """Match pre-ranked relaxed candidates for one formula against a reference CIF."""
    reference_path = reference_path.expanduser().resolve()
    reference = load_structure(reference_path)
    matcher = (config or StructureMatchConfig()).matcher()
    results = []
    for ranked in ranked_structures:
        result = StructureMatch(
            formula=formula,
            candidate_id=ranked.candidate_id,
            reference_path=reference_path,
            candidate_path=ranked.result_path,
            is_match=None,
            rms_distance=None,
            max_distance=None,
            enthalpy_per_atom_ev=ranked.enthalpy_per_atom_ev,
            relax_status="CONVERGED",
        )
        results.append(_evaluate_candidate(result, reference, matcher))
    return results


def _evaluate_candidate(result: StructureMatch, reference: Structure, matcher: StructureMatcher) -> StructureMatch:
    try:
        candidate = load_structure(result.candidate_path)
        if (
            not candidate.is_ordered
            or not len(candidate)
            or not math.isfinite(candidate.volume)
            or candidate.volume <= 0
        ):
            raise ValueError("Structure must be nonempty, ordered and have a finite positive volume")
        if any(not math.isfinite(float(x)) for site in candidate.frac_coords for x in site):
            raise ValueError("Structure contains nonfinite coordinates")
    except Exception as error:
        return replace(result, is_match=None, evaluation="parse_error", reason=str(error))
    try:
        matched, rms, maximum, reason = _match_loaded_structures(reference, candidate, matcher)
        return replace(result, is_match=matched, rms_distance=rms, max_distance=maximum, reason=reason)
    except Exception as error:
        return replace(result, is_match=None, evaluation="match_error", reason=str(error))


def match_lowest_energy_structures(
    formula: str, reference_path: Path, run: Path, n: int = 1, config: StructureMatchConfig | None = None
) -> list[StructureMatch]:
    """Select the lowest-energy relaxed candidates, then compare each one to ``reference_path``."""
    ranked = select_lowest_energy_structures(formula, n, run)
    return match_ranked_structures(formula, reference_path, ranked, config)


def match_benchmark_csv(
    csv_path: Path,
    run: Path,
    n: int | None = None,
    config: StructureMatchConfig | None = None,
    *,
    stage: str = "relax",
    task_id: str | None = None,
) -> list[StructureMatch]:
    """Compare committed inputs and/or converged endpoints; None means all candidates.

    Data errors have an unknown match label and remain separate from actual geometric negatives.
    Only a relaxation-only request can select a lowest-enthalpy Top-N subset.
    """
    if stage not in {"generation", "relax", "both"}:
        raise ValueError("stage 必须是 generation、relax 或 both。")
    if n is not None and (isinstance(n, bool) or not isinstance(n, int) or n < 1):
        raise ValueError("n 必须大于 0，或使用 None 匹配全部候选。")
    if stage != "relax" and n is not None:
        raise ValueError("数值 --top-n 仅用于 --stage relax；generation/both 必须匹配全部候选。")
    run = run.expanduser().resolve()
    manifest, run_error = None, None
    try:
        manifest = read_run(run)
    except Exception as error:
        run_error = str(error)  # Preserve legacy report semantics for malformed manifests.
    if manifest is not None and "tasks" in manifest["spec"]:
        from cryoxplorer.evaluation.tasks import match_task_run

        return match_task_run(csv_path, run, n=n, config=config, stage=stage, task_id=task_id, manifest=manifest)
    if csv_path is None or task_id is not None:
        raise ValueError("Formula matching requires --csv; --task-id is only for task runs")
    csv_path, run = csv_path.expanduser().resolve(), run.expanduser().resolve()
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = {"formula", "reference_cif"} - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"benchmark CSV 缺少列：{', '.join(sorted(missing))}")
        rows = list(reader)
    if not rows:
        raise ValueError("benchmark CSV 没有数据行。")
    stages = ("generation", "relax") if stage == "both" else (stage,)
    results, seen = [], set()
    for row in rows:
        formula = (row.get("formula") or "").strip()
        reference_text = (row.get("reference_cif") or "").strip()
        reference_path = (
            None
            if reference_text.casefold() in MISSING_REFERENCE_VALUES
            else _resolve_reference_path(reference_text, csv_path.parent).resolve()
        )
        reason = None
        if not formula:
            reason = "benchmark CSV 的 formula 为空"
        elif reference_path is None:
            reason = "benchmark CSV 的 reference_cif 为空"
        if reason:
            results.extend(
                _failed_system_match(formula, reference_path, reason, item, "reference_error") for item in stages
            )
            continue
        try:
            formula = normalize_formula(formula)
        except ValueError as error:
            results.extend(
                _failed_system_match(formula, reference_path, str(error), item, "input_error") for item in stages
            )
            continue
        identity = (formula, reference_path)
        if identity in seen:
            raise ValueError(f"benchmark CSV 包含重复 formula/reference：{formula}")
        seen.add(identity)
        try:
            reference = load_structure(reference_path)
        except Exception as error:
            results.extend(
                _failed_system_match(formula, reference_path, str(error), item, "reference_error") for item in stages
            )
            continue
        if run_error is not None or formula not in manifest["spec"]["formulas"]:
            reason = run_error or f"Formula is not in run: {formula}"
            results.extend(_failed_system_match(formula, reference_path, reason, item, "run_error") for item in stages)
            continue
        matcher = (config or StructureMatchConfig()).matcher()
        candidates = {item: [] for item in stages}
        formula_dir = run / formula
        for record_path in sorted((formula_dir / "records").glob("a*.json")):
            record = {}
            try:
                if record_path.is_symlink():
                    raise ValueError("Candidate commit cannot be a symlink")
                record = json.loads(record_path.read_text())
                if not isinstance(record, dict):
                    raise ValueError("Candidate commit must be an object")
                if record_path != commit_path(formula_dir, record["attempt"]):
                    raise ValueError("Candidate commit filename mismatch")
                # Validate only records relevant to the requested stage, retaining full commit checks.
                if stage == "relax" and record.get("status") in {
                    "GENERATED",
                    "GENERATION_FAILED",
                    "NONCONVERGED",
                    "INVALID",
                }:
                    continue
                validate_commit(formula_dir, record, manifest=manifest)
            except Exception as error:
                status = record.get("status") if isinstance(record, dict) else None
                candidate_id = record.get("candidate_id", "") if isinstance(record, dict) else ""
                status = status if isinstance(status, str) else None
                candidate_id = candidate_id if isinstance(candidate_id, str) else ""
                for item in stages:
                    if item == "relax" and status in {"GENERATED", "GENERATION_FAILED", "NONCONVERGED", "INVALID"}:
                        continue
                    candidates[item].append(
                        replace(
                            _failed_system_match(
                                formula, reference_path, f"{record_path}: {error}", item, "integrity_error"
                            ),
                            candidate_id=candidate_id,
                            relax_status=status,
                        )
                    )
                continue
            for item in stages:
                if item == "relax" and record["status"] != "CONVERGED":
                    continue
                key = "input_path" if item == "generation" else "result_path"
                result = StructureMatch(
                    formula,
                    record["candidate_id"],
                    reference_path,
                    None,
                    None,
                    None,
                    None,
                    stage=item,
                    relax_status=record["status"],
                )
                if key not in record:
                    candidates[item].append(
                        replace(result, evaluation="missing_structure", reason="No committed structure for this stage")
                    )
                    continue
                path = artifact_path(formula_dir, record[key], manifest=manifest)
                energy = record["energy_ev"] / record["atom_count"] if item == "relax" else None
                candidates[item].append(replace(result, candidate_path=path, enthalpy_per_atom_ev=energy))
        for item in stages:
            selected = sort_match_results(candidates[item])
            errors = [result for result in selected if result.evaluation != "evaluated"]
            valid = [result for result in selected if result.evaluation == "evaluated"]
            if n is not None:
                if len(valid) < n:
                    results.extend(errors)
                    results.append(
                        _failed_system_match(
                            formula,
                            reference_path,
                            f"{formula} 的有效收敛结果不足：需要 {n} 个，实际 {len(valid)} 个。",
                            item,
                            "insufficient_candidates",
                        )
                    )
                    continue
                valid = valid[:n]
            results.extend(errors)
            results.extend(_evaluate_candidate(result, reference, matcher) for result in valid)
            if not selected:
                results.append(
                    _failed_system_match(
                        formula, reference_path, "No eligible committed candidates", item, "no_candidates"
                    )
                )
    return sort_match_results(results)


def _failed_system_match(
    formula: str,
    reference_path: Path | None,
    reason: str,
    stage: str = "relax",
    evaluation: str = "run_error",
) -> StructureMatch:
    return StructureMatch(
        formula=formula,
        candidate_id="",
        reference_path=reference_path,
        candidate_path=None,
        is_match=None,
        rms_distance=None,
        max_distance=None,
        reason=reason,
        stage=stage,
        evaluation=evaluation,
    )


def sort_match_results(results: Iterable[StructureMatch]) -> list[StructureMatch]:
    return sorted(
        results,
        key=lambda item: (
            item.task_id or "",
            item.formula,
            str(item.reference_path or ""),
            {"generation": 0, "relax": 1}[item.stage],
            item.enthalpy_per_atom_ev
            if item.stage == "relax" and item.enthalpy_per_atom_ev is not None
            else float("inf"),
            item.candidate_id,
        ),
    )


def match_summary(results: Iterable[StructureMatch]) -> list[dict]:
    grouped = {}
    for result in sort_match_results(results):
        grouped.setdefault((result.task_id, result.formula, str(result.reference_path or ""), result.stage), []).append(
            result
        )
    summaries = []
    for (task_id, formula, reference, stage), group in grouped.items():
        matched = sum(item.is_match is True for item in group)
        errors = sum(item.is_match is None for item in group)
        status = "success" if matched else "unknown" if errors else "fail"
        summaries.append(
            {
                **({"task_id": task_id} if task_id is not None else {}),
                "formula": formula,
                "reference_path": reference,
                "stage": stage,
                "candidate_count": sum(bool(item.candidate_id) for item in group),
                "evaluated_count": sum(item.is_match is not None for item in group),
                "match_count": matched,
                "mismatch_count": sum(item.is_match is False for item in group),
                "error_count": sum(item.is_match is None and item.evaluation != "no_candidates" for item in group),
                "status": status,
            }
        )
    return summaries


def write_formula_summary_csv(results: Iterable[StructureMatch], output_path: Path) -> Path:
    rows = match_summary(results)
    fields = (
        "formula",
        "reference_path",
        "stage",
        "candidate_count",
        "evaluated_count",
        "match_count",
        "mismatch_count",
        "error_count",
        "status",
    )
    output_path = output_path.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if any("task_id" in row for row in rows):
        fields = (*fields, "task_id")
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return output_path


def write_match_csv(results: Iterable[StructureMatch], output_path: Path) -> Path:
    """Write matching results as UTF-8 CSV and return the resolved output path."""
    output_path = output_path.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        results = sort_match_results(results)
        fields = (*MATCH_FIELDS, "task_id") if any(item.task_id is not None for item in results) else MATCH_FIELDS
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(item.to_dict() for item in results)
    return output_path


def write_match_split_csv(results: Iterable[StructureMatch], success_path: Path, fail_path: Path) -> tuple[Path, Path]:
    """Group by formula/reference/stage; unknown groups remain in the main report and summary."""
    results = sort_match_results(results)
    statuses = {
        (row.get("task_id"), row["formula"], row["reference_path"], row["stage"]): row["status"]
        for row in match_summary(results)
    }
    classified = {"success": [], "fail": []}
    for result in results:
        status = statuses[(result.task_id, result.formula, str(result.reference_path or ""), result.stage)]
        if status in classified:
            classified[status].append((result, status))

    output_paths = {"success": success_path.expanduser().resolve(), "fail": fail_path.expanduser().resolve()}
    for status, output_path in output_paths.items():
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8", newline="") as handle:
            extra = ("task_id",) if any(item.task_id is not None for item in results) else ()
            writer = csv.DictWriter(handle, fieldnames=(*MATCH_FIELDS, *extra, "status"))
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
        target_dir = output_dir / result.stage
        if result.task_id is not None:
            from cryoxplorer.records import component

            target_dir = target_dir / component(result.task_id)
        target_dir = target_dir / formula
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
