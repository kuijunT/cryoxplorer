"""Reference structure discovery, Materials Project enrichment, and CIF management."""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pymatgen.core import Composition, Structure
from pymatgen.io.cif import CifWriter

from cryoxplorer.datasets.mp import (
    DEFAULT_MP_TIMEOUT,
    index_mp_structures,
    query_mp_documents,
    select_mp_structure,
)
from cryoxplorer.datasets.schema import (
    is_missing_reference,
    json_text,
    load_rows,
    normalize_formula,
    normalize_structure,
    resolve_reference_path,
    safe_name,
    structure_fields,
    write_rows,
)


@dataclass(frozen=True)
class ReferenceIssue:
    """A row-level reference resolution problem."""

    row_number: int
    formula: str
    material_id: str
    system_id: str
    reason: str


def prepare_reference_cifs(
    rows: list[dict[str, str]],
    output_dir: str | Path,
    *,
    reference_dir: str | Path | None = None,
    from_mp: bool = False,
    api_key: str | None = None,
    timeout: int = DEFAULT_MP_TIMEOUT,
    csv_parent: Path | None = None,
    reference_root: str | Path | None = None,
) -> tuple[list[dict[str, str]], list[ReferenceIssue]]:
    """Resolve references for builder rows and return enriched rows plus row-level issues."""
    dataset_dir = Path(output_dir).expanduser().resolve()
    reference_root = Path(reference_root).expanduser().resolve() if reference_root else dataset_dir / "references"
    source_root = Path(reference_dir).expanduser().resolve() if reference_dir else None
    csv_parent = (csv_parent or dataset_dir).expanduser().resolve()
    enriched = [dict(row) for row in rows]
    issues: list[ReferenceIssue] = []
    pending: list[tuple[int, dict[str, str]]] = []

    for index, row in enumerate(enriched, start=2):
        row_number = _row_number(row, index)
        raw_formula = row.get("formula", "").strip()
        raw_composition = row.get("composition", "").strip()
        try:
            formula = _row_formula(row)
        except ValueError as error:
            if row.get("material_id", "").strip().startswith("mp-") and not raw_formula and not raw_composition:
                formula = ""
            else:
                issues.append(_issue(row_number, row, str(error)))
                continue
        if not formula and not row.get("material_id", "").strip().startswith("mp-"):
            issues.append(_issue(row_number, row, "行缺少 formula 或有效 material_id"))
            continue
        row["formula"] = formula
        row.setdefault("source", "")
        row.setdefault("material_id", "")
        system_id = row.get("system_id", "").strip()
        row["system_id"] = system_id or _system_id(row, formula or row.get("material_id", "material"), row_number)

        if not is_missing_reference(row.get("reference_cif", "")):
            source_path = resolve_reference_path(row["reference_cif"], csv_parent)
            try:
                structure = _read_cif(source_path)
                _publish_reference(row, structure, dataset_dir, reference_root, "existing-cif")
            except (OSError, ValueError) as error:
                issues.append(_issue(row_number, row, str(error)))
            continue

        candidate = _find_user_reference(source_root, formula, row.get("material_id", "")) if formula else None
        if candidate is not None:
            try:
                structure = _read_cif(candidate)
                _publish_reference(row, structure, dataset_dir, reference_root, "user-cif")
            except (OSError, ValueError) as error:
                issues.append(_issue(row_number, row, str(error)))
            continue

        local_structure = _structure_from_row(row)
        if local_structure is not None:
            _publish_reference(row, local_structure, dataset_dir, reference_root, "input-structure")
            continue

        pending.append((row_number, row))

    if pending and from_mp:
        _resolve_from_mp(pending, dataset_dir, reference_root, api_key, timeout, issues)
    elif pending:
        issues.extend(
            _issue(number, row, "缺少 reference CIF；未启用 Materials Project 查询") for number, row in pending
        )

    return enriched, issues


def get_mp_references_structure(
    input_csv: str | Path,
    output_dir: str | Path | None = None,
    *,
    output_csv: str | Path | None = None,
    missing_csv: str | Path | None = None,
    api_key: str | None = None,
    timeout: int = DEFAULT_MP_TIMEOUT,
) -> Path:
    """Resolve missing references in a CSV and return the enriched CSV path."""
    input_path = Path(input_csv).expanduser().resolve()
    output_path = Path(output_csv or input_path).expanduser().resolve()
    reference_dir = Path(output_dir or input_path.parent).expanduser().resolve()
    fields, rows = load_rows(input_path)
    enriched, issues = _prepare_flat_rows(rows, reference_dir, input_path.parent, api_key, timeout)
    if output_path.parent != input_path.parent:
        for row in enriched:
            value = row.get("reference_cif", "")
            if value and not is_missing_reference(value):
                row["reference_cif"] = _relative_path(
                    resolve_reference_path(value, input_path.parent), output_path.parent
                )
    if "reference_cif" not in fields:
        fields.append("reference_cif")
    for row in enriched:
        row.setdefault("reference_cif", "无")
    write_rows(output_path, enriched, fields)
    if missing_csv is not None:
        _write_issues(Path(missing_csv), issues)
    return output_path


def _prepare_flat_rows(
    rows: list[dict[str, str]], reference_dir: Path, csv_parent: Path, api_key: str | None, timeout: int
) -> tuple[list[dict[str, str]], list[ReferenceIssue]]:
    """Use the same resolver for the standalone CSV-oriented API."""
    dataset_dir = csv_parent
    prepared = [dict(row) for row in rows]
    pending: list[tuple[int, dict[str, str]]] = []
    pending_indices: set[int] = set()
    issues: list[ReferenceIssue] = []
    for index, row in enumerate(prepared):
        row["_row_number"] = str(index + 2)
        if is_missing_reference(row.get("reference_cif", "")):
            pending.append((index, row))
            pending_indices.add(index)
            continue
        try:
            _read_cif(resolve_reference_path(row["reference_cif"], csv_parent))
        except (OSError, ValueError) as error:
            issues.append(_issue(index + 2, row, str(error)))
    if pending:
        pending_rows, pending_issues = prepare_reference_cifs(
            [row for _, row in pending],
            dataset_dir,
            from_mp=True,
            api_key=api_key,
            timeout=timeout,
            csv_parent=csv_parent,
            reference_root=reference_dir,
        )
        for (index, _), row in zip(pending, pending_rows):
            prepared[index] = row
        issues.extend(pending_issues)
    for index, row in enumerate(prepared):
        if index not in pending_indices:
            continue
        if row.get("reference_cif") and not is_missing_reference(row["reference_cif"]):
            path = resolve_reference_path(row["reference_cif"], csv_parent)
            row["reference_cif"] = _relative_path(path, csv_parent)
    for row in prepared:
        row.setdefault("reference_cif", "无")
    return prepared, issues


def _resolve_from_mp(
    pending: list[tuple[int, dict[str, str]]],
    dataset_dir: Path,
    reference_root: Path,
    api_key: str | None,
    timeout: int,
    issues: list[ReferenceIssue],
) -> None:
    """Query MP once for all pending rows and attach the selected structure to each row."""
    if not api_key:
        api_key = os.environ.get("MP_API_KEY", "")
    if not api_key:
        issues.extend(_issue(number, row, "需要 MP_API_KEY 才能查询 Materials Project") for number, row in pending)
        return

    exact_ids = sorted(
        {row.get("material_id", "").strip() for _, row in pending if row.get("material_id", "").startswith("mp-")}
    )
    formulas = sorted(
        {
            row["formula"]
            for _, row in pending
            if row.get("formula") and not row.get("material_id", "").strip().startswith("mp-")
        }
    )
    documents = query_mp_documents(api_key, material_ids=exact_ids, formulas=formulas, timeout=timeout)

    by_id, by_formula = index_mp_structures(documents)

    for row_number, row in pending:
        material_id = row.get("material_id", "").strip()
        formula = row["formula"]
        selected = select_mp_structure(by_id, by_formula, formula=formula, material_id=material_id)
        if selected is None:
            reason = (
                "MP 结构与 formula 组成不一致"
                if material_id.startswith("mp-") and by_id.get(material_id)
                else "MP 中没有有效结构"
            )
            issues.append(_issue(row_number, row, reason))
            row["reference_cif"] = "无"
            continue
        selected_id, structure, energy = selected
        if not formula:
            formula = structure.composition.reduced_formula
            row["formula"] = formula
        row["material_id"] = selected_id
        _publish_reference(
            row,
            structure,
            dataset_dir,
            reference_root,
            "Materials Project",
            energy_above_hull=energy,
            candidate_count=1 if selected_id == material_id else len(by_formula.get(formula, [])),
        )


def _publish_reference(
    row: dict[str, str],
    structure: Structure,
    dataset_dir: Path,
    reference_root: Path,
    source: str,
    energy_above_hull: float | None = None,
    candidate_count: int = 1,
) -> None:
    """Validate, write deterministically, and attach a reference CIF to one row."""
    expected = Composition(row["formula"]).reduced_composition
    if structure.composition.reduced_composition != expected:
        raise ValueError(f"reference 结构与 formula 组成不一致：{row['formula']}")
    material_id = row.get("material_id", "").strip()
    filename = f"ref_{safe_name(row['formula'])}"
    if material_id:
        filename += f"__{safe_name(material_id)}"
    target = reference_root / f"{filename}.cif"
    cif_text = str(CifWriter(structure)).rstrip() + "\n"
    if target.exists():
        existing = _read_cif(target)
        existing_text = str(CifWriter(existing)).rstrip() + "\n"
        if existing_text != cif_text:
            raise FileExistsError(f"reference CIF 已存在且内容不同：{target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.write_text(cif_text, encoding="utf-8")
    composition, structure_json = structure_fields(structure)
    row["composition"] = composition
    row["structure"] = structure_json
    metadata = _json_object(row.get("metadata", ""))
    metadata.update(
        {
            "reference_source": source,
            "selected_material_id": material_id,
            "candidate_count": candidate_count,
        }
    )
    if energy_above_hull is not None and math.isfinite(energy_above_hull):
        metadata["energy_above_hull"] = energy_above_hull
    row["metadata"] = json_text(metadata)
    row["source"] = row.get("source", "").strip() or source
    row["reference_cif"] = _relative_path(target, dataset_dir)


def _find_user_reference(reference_dir: Path | None, formula: str, material_id: str) -> Path | None:
    if reference_dir is None or not formula:
        return None
    candidates = []
    if material_id.strip():
        candidates.append(reference_dir / f"ref_{safe_name(formula)}__{safe_name(material_id)}.cif")
    candidates.append(reference_dir / f"ref_{safe_name(formula)}.cif")
    return next((path for path in candidates if path.is_file()), None)


def _row_number(row: dict[str, str], fallback: int) -> int:
    try:
        return int(row.get("_row_number", fallback))
    except (TypeError, ValueError):
        return fallback


def _read_cif(path: Path) -> Structure:
    if not path.is_file():
        raise FileNotFoundError(f"reference CIF 不存在：{path}")
    try:
        structure = Structure.from_file(path)
    except Exception as error:
        raise ValueError(f"reference CIF 无法解析：{path}") from error
    if not structure.is_ordered:
        raise ValueError(f"reference CIF 不是有序结构：{path}")
    return structure


def _structure_from_row(row: dict[str, str]) -> Structure | None:
    value = (row.get("cif_string") or "").strip()
    if value:
        try:
            return Structure.from_str(value, fmt="cif")
        except Exception as error:
            raise ValueError("输入 cif_string 无法解析") from error
    value = (row.get("structure") or "").strip()
    if value:
        try:
            structure = normalize_structure(json.loads(value))
        except Exception as error:
            raise ValueError("输入 structure JSON 无法解析") from error
        if structure is None:
            raise ValueError("输入 structure JSON 不是有效 Pymatgen 结构")
        return structure
    return None


def _row_formula(row: dict[str, str]) -> str:
    value = row.get("formula", "").strip()
    if value:
        return normalize_formula(value)
    composition = row.get("composition", "").strip()
    if composition:
        try:
            value = composition if not composition.startswith("{") else Composition(json.loads(composition)).formula
            return normalize_formula(value)
        except Exception as error:
            raise ValueError("composition 无法转换为 formula") from error
    structure = _structure_from_row(row)
    if structure is not None:
        return structure.composition.reduced_formula
    raise ValueError("行缺少 formula、composition 或 structure。")


def _system_id(row: dict[str, str], formula: str, row_number: int) -> str:
    source = safe_name(row.get("source", "input").strip() or "input")
    material_id = row.get("material_id", "").strip()
    suffix = safe_name(material_id) if material_id else f"row-{row_number - 1:06d}"
    return f"{source}-{safe_name(formula)}-{suffix}"


def _issue(row_number: int, row: dict[str, str], reason: str) -> ReferenceIssue:
    return ReferenceIssue(
        row_number, row.get("formula", ""), row.get("material_id", ""), row.get("system_id", ""), reason
    )


def _json_object(value: str) -> dict[str, Any]:
    if not value.strip():
        return {}
    try:
        parsed = json.loads(value)
    except Exception:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _relative_path(path: Path, parent: Path) -> str:
    return Path(os.path.relpath(path.resolve(), parent.resolve())).as_posix()


def _write_issues(path: Path, issues: list[ReferenceIssue]) -> None:
    fields = ("row_number", "formula", "material_id", "system_id", "reason")
    rows = [issue.__dict__ for issue in issues]
    write_rows(path, rows, fields)
