"""Download Materials Project reference structures requested by a benchmark CSV."""

from __future__ import annotations

import argparse
import csv
import math
import os
import sys
from pathlib import Path
from typing import Any

from pymatgen.core import Composition, Structure
from pymatgen.io.cif import CifWriter

from airss_benchmark.datasets.benchmark import normalize_material_id, normalize_structure, safe_name


def download_mp_references(
    csv_path: Path, output_dir: Path | None = None, api_key: str = "", timeout: int = 180,
    missing_csv: Path | None = None, output_csv: Path | None = None
) -> dict[str, Path]:
    """Annotate a benchmark CSV with local MP reference paths and optionally download CIFs."""
    from mp_api.client import MPRester

    csv_path = csv_path.expanduser().resolve()
    output_dir = output_dir.expanduser().resolve() if output_dir else None
    output_csv = (output_csv or csv_path).expanduser().resolve()
    if not api_key:
        raise ValueError("Materials Project API key 不能为空。")
    if output_dir is not None and output_dir.exists() and not output_dir.is_dir():
        raise NotADirectoryError(f"输出目标不是目录：{output_dir}")
    try:
        with csv_path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if "formula" not in (reader.fieldnames or []):
                raise ValueError(f"{csv_path} 缺少 formula 列。")
            rows = list(reader)
    except OSError as error:
        raise FileNotFoundError(f"无法读取 CSV：{csv_path}") from error
    if not rows:
        raise ValueError(f"{csv_path} 没有数据行。")

    requests: dict[str, str] = {}
    missing: list[dict[str, str]] = []
    for row in rows:
        formula_text = (row.get("formula") or "").strip()
        if not formula_text:
            missing.append({
                "formula": "", "material_id": (row.get("material_id") or "").strip(), "reason": "formula 为空"
            })
            continue
        try:
            formula = Composition(formula_text).reduced_formula
        except Exception:
            missing.append({
                "formula": formula_text, "material_id": (row.get("material_id") or "").strip(),
                "reason": "formula 无效",
            })
            continue
        material_id = (row.get("material_id") or "").strip()
        material_id = material_id if material_id.startswith("mp-") else ""
        if formula in requests and requests[formula] != material_id:
            raise ValueError(f"{formula} 在 CSV 中对应多个 material_id。")
        requests[formula] = material_id

    exact_ids = sorted({material_id for material_id in requests.values() if material_id})
    fallback_formulas = sorted(formula for formula, material_id in requests.items() if not material_id)
    fields = ["material_id", "structure", "energy_above_hull"]
    documents: list[Any] = []
    if exact_ids or fallback_formulas:
        with MPRester(api_key, timeout=timeout) as mpr:
            if exact_ids:
                documents.extend(mpr.materials.summary.search(
                    material_ids=exact_ids, deprecated=False, all_fields=False, fields=fields
                ))
            if fallback_formulas:
                documents.extend(mpr.materials.summary.search(
                    formula=fallback_formulas, deprecated=False, all_fields=False, fields=fields
                ))

    by_id: dict[str, tuple[Structure, float]] = {}
    by_formula: dict[str, list[tuple[float, str, Structure]]] = {}
    for document in documents:
        material_value = document.get("material_id") if isinstance(document, dict) else document.material_id
        structure_value = document.get("structure") if isinstance(document, dict) else document.structure
        energy_value = document.get("energy_above_hull") if isinstance(document, dict) else document.energy_above_hull
        structure = normalize_structure(structure_value)
        if structure is None or not structure.is_ordered:
            continue
        material_id = normalize_material_id(material_value)
        energy = float(energy_value) if energy_value is not None else math.inf
        formula = structure.composition.reduced_formula
        by_id[material_id] = (structure, energy)
        by_formula.setdefault(formula, []).append((energy, material_id, structure))

    selected: dict[str, tuple[str, Structure]] = {}
    for formula, material_id in requests.items():
        if material_id:
            candidate = by_id.get(material_id)
            if candidate is None or candidate[0].composition.reduced_formula != formula:
                missing.append({
                    "formula": formula, "material_id": material_id,
                    "reason": "MP 中没有有效结构或组成不匹配",
                })
                continue
            selected[formula] = (material_id, candidate[0])
        elif by_formula.get(formula):
            _, selected_id, structure = min(by_formula[formula], key=lambda item: (item[0], item[1]))
            selected[formula] = (selected_id, structure)
        else:
            missing.append({
                "formula": formula, "material_id": "", "reason": "MP 中没有有效结构",
            })

    outputs: dict[str, Path] = {}
    pending: list[tuple[Path, str]] = []
    for formula, (material_id, structure) in selected.items():
        if output_dir is None:
            continue
        output_path = output_dir / f"{safe_name(formula)}__{safe_name(material_id)}.cif"
        cif_text = str(CifWriter(structure)).rstrip() + "\n"
        if output_path.exists() and output_path.read_text(encoding="utf-8") != cif_text:
            raise FileExistsError(f"参考结构已存在且内容不同：{output_path}")
        outputs[formula] = output_path
        pending.append((output_path, cif_text))
    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        for output_path, cif_text in pending:
            if not output_path.exists():
                output_path.write_text(cif_text, encoding="utf-8")

    fields = list(reader.fieldnames or [])
    if "reference_cif" not in fields:
        fields.append("reference_cif")
    for row in rows:
        formula = (row.get("formula") or "").strip()
        try:
            formula = Composition(formula).reduced_formula
        except Exception:
            formula = ""
        selected_reference = selected.get(formula)
        if selected_reference is None:
            row["reference_cif"] = "无"
            continue
        material_id = selected_reference[0]
        if output_dir is not None:
            row["reference_cif"] = str(output_dir / f"{safe_name(formula)}__{safe_name(material_id)}.cif")
        else:
            row["reference_cif"] = (row.get("reference_cif") or "").strip() or "无"
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows({field: row.get(field, "") for field in fields} for row in rows)

    if missing_csv is not None:
        missing_csv = missing_csv.expanduser().resolve()
        missing_csv.parent.mkdir(parents=True, exist_ok=True)
        with missing_csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=("formula", "material_id", "reason"))
            writer.writeheader()
            writer.writerows(missing)
    return outputs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Add MP reference paths to a benchmark CSV and optionally download CIFs."
    )
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument(
        "--output-csv", type=Path,
        help="Augmented CSV path; defaults to updating the input CSV in place.",
    )
    parser.add_argument("--output-dir", type=Path, help="Optional directory for downloaded reference CIFs.")
    parser.add_argument("--missing-csv", type=Path, help="Optional CSV path for structures unavailable in MP.")
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args(argv)
    try:
        api_key = os.environ.get("MP_API_KEY", "")
        outputs = download_mp_references(
            args.csv, args.output_dir, api_key, args.timeout, args.missing_csv, args.output_csv
        )
    except (OSError, RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    output_csv = (args.output_csv or args.csv).expanduser().resolve()
    print(f"已写入带 reference_cif 列的 CSV：{output_csv}")
    if args.output_dir is not None:
        print(f"已下载 {len(outputs)} 个参考结构到 {args.output_dir.expanduser().resolve()}。")
    if args.missing_csv is not None:
        print(f"缺失记录已写入 {args.missing_csv.expanduser().resolve()}。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
