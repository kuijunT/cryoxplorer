"""Shared CSV schema, structure serialization, and dataset validation helpers."""

from __future__ import annotations

import csv
import json
import os
import re
from pathlib import Path
from typing import Any

from pymatgen.core import Composition, Structure

STANDARD_COLUMNS = (
    "system_id",
    "source",
    "material_id",
    "formula",
    "composition",
    "structure",
    "reference_cif",
    "metadata",
)
MISSING_REFERENCE_VALUES = frozenset(("", "无", "none", "null", "nan"))


def normalize_structure(value: Any) -> Structure | None:
    """Convert a Structure or Structure dictionary to Structure."""
    if isinstance(value, Structure):
        return value
    if isinstance(value, dict):
        try:
            return Structure.from_dict(value)
        except Exception:
            return None
    return None


def safe_name(value: str) -> str:
    """Return a stable path-safe component."""
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip()).strip("._-")
    if not name:
        raise ValueError(f"无法从 {value!r} 生成安全名称。")
    return name


def normalize_formula(value: str) -> str:
    """Return a canonical reduced formula suitable for dataset rows and directories."""
    text = str(value or "").strip()
    if not text:
        raise ValueError("formula 不能为空。")
    try:
        formula = Composition(text).reduced_formula
        if "(" in formula or ")" in formula:
            formula = re.sub(r"(?<=[A-Za-z])1(?=\s|$)", "", Composition(text).alphabetical_formula).replace(" ", "")
    except Exception as error:
        raise ValueError(f"formula 无效：{text!r}") from error
    if not formula or formula in {".", ".."} or any(char in formula for char in ("/", "\\", "\0", "\t", "\n")):
        raise ValueError(f"规范化 formula 不能用作路径：{formula!r}")
    return formula


def is_missing_reference(value: Any) -> bool:
    """Return whether a reference field is empty or uses the project missing marker."""
    return str(value or "").strip().casefold() in MISSING_REFERENCE_VALUES


def resolve_reference_path(value: str, csv_parent: Path) -> Path:
    """Resolve a reference path relative to its dataset CSV."""
    path = Path(str(value).strip()).expanduser()
    return path if path.is_absolute() else csv_parent / path


def load_rows(path: str | Path) -> tuple[list[str], list[dict[str, str]]]:
    """Read CSV rows while preserving the input column order and unknown fields."""
    path = Path(path).expanduser().resolve()
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            fields = list(reader.fieldnames or [])
            rows = [{field: (value or "") for field, value in row.items() if field is not None} for row in reader]
    except OSError as error:
        raise FileNotFoundError(f"无法读取 CSV：{path}") from error
    if "formula" not in fields and "composition" not in fields and "material_id" not in fields:
        raise ValueError(f"{path} 缺少 formula、composition 或 material_id 列。")
    if not rows:
        raise ValueError(f"{path} 没有数据行。")
    return fields, rows


def write_rows(path: str | Path, rows: list[dict[str, Any]], fields: list[str] | tuple[str, ...]) -> Path:
    """Atomically write CSV rows and return the resolved path."""
    path = Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields), extrasaction="ignore")
        writer.writeheader()
        writer.writerows({field: row.get(field, "") for field in fields} for row in rows)
    os.replace(temporary, path)
    return path


def json_text(value: Any) -> str:
    """Serialize JSON fields deterministically for CSV storage."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def structure_fields(structure: Structure) -> tuple[str, str]:
    """Return deterministic composition and structure JSON values."""
    return json_text(structure.composition.as_dict()), json_text(structure.as_dict())


def validate_dataset(rows: list[dict[str, str]], csv_parent: Path, require_standard: bool = True) -> None:
    """Validate formulas, JSON fields, reference files, and structure compositions."""
    csv_parent = Path(csv_parent).expanduser().resolve()
    required = {"formula", "reference_cif"}
    if require_standard:
        required.update(STANDARD_COLUMNS)
    if rows and (missing := required - set(rows[0])):
        raise ValueError(f"dataset 缺少必要列：{', '.join(sorted(missing))}")

    seen_ids: set[str] = set()
    for row_number, row in enumerate(rows, start=2):
        formula = normalize_formula(row.get("formula", ""))
        if row.get("formula", "").strip() != formula:
            raise ValueError(f"dataset 第 {row_number} 行 formula 未规范化：{row.get('formula', '')!r}")
        system_id = row.get("system_id", "").strip()
        if require_standard and not system_id:
            raise ValueError(f"dataset 第 {row_number} 行缺少 system_id。")
        if system_id and system_id in seen_ids:
            raise ValueError(f"dataset 第 {row_number} 行 system_id 重复：{system_id}")
        seen_ids.add(system_id)

        reference_value = row.get("reference_cif", "").strip()
        if is_missing_reference(reference_value):
            raise ValueError(f"dataset 第 {row_number} 行缺少 reference_cif。")
        reference_path = resolve_reference_path(reference_value, csv_parent)
        if not reference_path.is_file():
            raise FileNotFoundError(f"dataset 第 {row_number} 行 reference CIF 不存在：{reference_path}")
        try:
            reference = Structure.from_file(reference_path)
        except Exception as error:
            raise ValueError(f"dataset 第 {row_number} 行 reference CIF 无法解析：{reference_path}") from error
        if reference.composition.reduced_composition != Composition(formula).reduced_composition:
            raise ValueError(f"dataset 第 {row_number} 行 reference CIF 与 formula 组成不一致。")

        for field in ("composition", "structure", "metadata"):
            if require_standard and not row.get(field, "").strip():
                raise ValueError(f"dataset 第 {row_number} 行缺少 {field}。")
        if row.get("composition", "").strip():
            try:
                composition = Composition(json.loads(row["composition"]))
            except Exception as error:
                raise ValueError(f"dataset 第 {row_number} 行 composition JSON 无效。") from error
            if composition.reduced_composition != reference.composition.reduced_composition:
                raise ValueError(f"dataset 第 {row_number} 行 composition 与 reference CIF 不一致。")
        if row.get("structure", "").strip():
            try:
                structure = normalize_structure(json.loads(row["structure"]))
            except Exception as error:
                raise ValueError(f"dataset 第 {row_number} 行 structure JSON 无效。") from error
            structure_matches = (
                structure is not None
                and structure.composition.reduced_composition == reference.composition.reduced_composition
            )
            if not structure_matches:
                raise ValueError(f"dataset 第 {row_number} 行 structure 与 reference CIF 不一致。")
        if row.get("metadata", "").strip():
            try:
                json.loads(row["metadata"])
            except Exception as error:
                raise ValueError(f"dataset 第 {row_number} 行 metadata JSON 无效。") from error


def load_dataset(path: str | Path) -> list[dict[str, str]]:
    """Load and validate a complete standard dataset."""
    fields, rows = load_rows(path)
    missing = set(STANDARD_COLUMNS) - set(fields)
    if missing:
        raise ValueError(f"dataset 缺少必要列：{', '.join(sorted(missing))}")
    validate_dataset(rows, Path(path).expanduser().resolve().parent)
    return rows
