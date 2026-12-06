"""Build reproducible benchmark subsets from Materials Project or CSV structures."""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pandas as pd
from pymatgen.core import Composition, Structure
from pymatgen.io.cif import CifWriter
from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

from cryoxplorer.datasets.mp import (
    DEFAULT_MP_TIMEOUT,
    index_mp_structures,
    normalize_energy,
    normalize_material_id,
    query_mp_documents,
    select_mp_structure,
)
from cryoxplorer.datasets.schema import (
    is_missing_reference,
    normalize_formula,
    normalize_structure,
    resolve_reference_path,
    safe_name,
)

N_DIFFICULTY_LEVELS = 8
DEFAULT_LEVELS = ("L1", "L2", "L3", "L4")
CRYSTAL_SYSTEM_PENALTY = {
    "cubic": 0.0,
    "hexagonal": 1.0,
    "tetragonal": 1.0,
    "trigonal": 1.0,
    "orthorhombic": 2.0,
    "monoclinic": 3.0,
    "triclinic": 4.0,
}
CSV_COLUMNS = (
    "source",
    "material_id",
    "formula",
    "reference_cif",
    "difficulty",
    "complexity_score",
    "n_atoms",
    "n_elements",
    "n_inequivalent_sites",
    "crystal_system",
)


def fetch_from_mp(
    api_key: str, batch_size: int = 250, limit: int | None = None, timeout: int = DEFAULT_MP_TIMEOUT
) -> pd.DataFrame:
    """Fetch non-deprecated structures from Materials Project."""
    from mp_api.client import MPRester

    print("正在获取 Materials Project 中未弃用的 material_id……")
    rows: list[dict[str, Any]] = []
    with MPRester(api_key, timeout=timeout) as mpr:
        documents = mpr.materials.summary.search(
            deprecated=False, all_fields=False, fields=["material_id"], chunk_size=1000
        )
        material_ids = sorted(
            {
                normalize_material_id(
                    document.material_id if not isinstance(document, dict) else document["material_id"]
                )
                for document in documents
            }
        )
        if limit is not None:
            material_ids = material_ids[:limit]
        print(f"待获取的 Materials Project 材料数量：{len(material_ids)}")

        batches = [material_ids[start : start + batch_size] for start in range(0, len(material_ids), batch_size)]
        for batch_index, batch_ids in enumerate(batches, start=1):
            print(f"获取结构批次 {batch_index}/{len(batches)}，ID 数量：{len(batch_ids)}")
            try:
                structure_docs = mpr.materials.summary.search(
                    material_ids=list(batch_ids),
                    deprecated=False,
                    fields=["material_id", "structure", "energy_above_hull"],
                    chunk_size=len(batch_ids),
                )
            except Exception as error:
                print(f"[批次失败] {type(error).__name__}: {error}")
                continue
            for document in structure_docs:
                structure = normalize_structure(
                    document.get("structure") if isinstance(document, dict) else document.structure
                )
                if structure is None:
                    continue
                material_id = normalize_material_id(
                    document["material_id"] if isinstance(document, dict) else document.material_id
                )
                energy_above_hull = (
                    document.get("energy_above_hull")
                    if isinstance(document, dict)
                    else getattr(document, "energy_above_hull", None)
                )
                rows.append(
                    {
                        "source": "Materials Project",
                        "material_id": material_id,
                        "formula": structure.composition.reduced_formula,
                        "structure": structure,
                        "energy_above_hull": energy_above_hull,
                    }
                )
    return _records_dataframe(rows)


def read_from_csv(
    path: Path, limit: int | None = None, *, api_key: str | None = None, timeout: int = DEFAULT_MP_TIMEOUT
) -> pd.DataFrame:
    """Read a metadata CSV and enrich its rows with Materials Project structures."""
    dataframe = pd.read_csv(path, encoding="utf-8-sig", nrows=limit)
    return _read_metadata_csv(dataframe, path, api_key=api_key, timeout=timeout)


def _read_metadata_csv(dataframe: pd.DataFrame, path: Path, *, api_key: str | None, timeout: int) -> pd.DataFrame:
    """Build structure records from formula/material metadata and MP references."""
    if "cif_string" in dataframe.columns:
        raise ValueError(f"{path} 不再支持 cif_string 输入；请使用仅含 formula/material_id 的元数据 CSV。")
    formula_columns = ("formula", "pretty_formula", "primitive_formula", "full_formula")
    available_formula_columns = [column for column in formula_columns if column in dataframe.columns]
    if "material_id" not in dataframe.columns and not available_formula_columns:
        raise ValueError(f"{path} 缺少 formula 或 material_id 列。")

    pending: list[tuple[int, str, str, str]] = []
    rows: list[dict[str, Any]] = []
    for row_number, item in enumerate(dataframe.to_dict(orient="records"), start=2):
        formula_text = ""
        for column in available_formula_columns:
            formula_text = _csv_text(item.get(column, ""))
            if formula_text:
                break
        material_id = _csv_text(item.get("material_id", ""))
        source = _csv_text(item.get("source", "")) or "Materials Project"
        try:
            formula = normalize_formula(formula_text) if formula_text else ""
        except Exception as error:
            raise ValueError(f"{path}:{row_number} 的 formula 无效：{formula_text!r}") from error

        structure = _load_reference_from_row(item, path.parent)
        if structure is not None:
            if formula and structure.composition.reduced_composition != Composition(formula).reduced_composition:
                raise ValueError(f"{path}:{row_number} 的 reference CIF 与 formula 组成不一致")
            rows.append(
                {
                    "source": source,
                    "material_id": material_id,
                    "formula": formula or structure.composition.reduced_formula,
                    "structure": structure,
                }
            )
            continue
        if not formula and not material_id.startswith("mp-"):
            raise ValueError(f"{path}:{row_number} 缺少 formula 或有效 material_id")
        pending.append((row_number, formula, material_id, source))

    if pending:
        if not api_key:
            raise RuntimeError("元数据 CSV 需要从 Materials Project 获取结构；请设置 MP_API_KEY。")
        material_ids = sorted({material_id for _, _, material_id, _ in pending if material_id.startswith("mp-")})
        formulas = sorted(
            {formula for _, formula, material_id, _ in pending if formula and not material_id.startswith("mp-")}
        )
        documents = query_mp_documents(api_key, material_ids=material_ids, formulas=formulas, timeout=timeout)
        rows.extend(_resolve_metadata_rows(pending, documents, path))
    return _records_dataframe(rows)


def _load_reference_from_row(row: dict[str, Any], csv_parent: Path) -> Structure | None:
    """Load a local reference CIF when a metadata row already points to one."""
    value = _csv_text(row.get("reference_cif", ""))
    if is_missing_reference(value):
        return None
    reference_path = resolve_reference_path(value, csv_parent)
    if not reference_path.is_file():
        raise FileNotFoundError(f"reference CIF 不存在：{reference_path}")
    try:
        return Structure.from_file(reference_path)
    except Exception as error:
        raise ValueError(f"reference CIF 无法解析：{reference_path}") from error


def _csv_text(value: Any) -> str:
    """Convert a pandas CSV scalar to stripped text without turning missing values into ``nan``."""
    if value is None:
        return ""
    try:
        if bool(pd.isna(value)):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _resolve_metadata_rows(
    pending: list[tuple[int, str, str, str]], documents: list[Any], path: Path
) -> list[dict[str, Any]]:
    """Select exact IDs or the lowest-hull formula candidate for metadata rows."""
    by_id, by_formula = index_mp_structures(documents)

    rows: list[dict[str, Any]] = []
    for row_number, formula, material_id, source in pending:
        selected = select_mp_structure(by_id, by_formula, formula=formula, material_id=material_id)
        if selected is None:
            print(f"未找到参考结构：formula={formula or '无'}，material_id={material_id or '无'}")
            raise ValueError(f"{path}:{row_number} 在 Materials Project 中没有找到有效参考结构")
        selected_id, structure, selected_energy = selected
        rows.append(
            {
                "source": source,
                "material_id": selected_id,
                "formula": formula or structure.composition.reduced_formula,
                "structure": structure,
                "energy_above_hull": selected_energy,
            }
        )
    return rows


def _records_dataframe(rows: list[dict[str, Any]]) -> pd.DataFrame:
    if not rows:
        raise RuntimeError("没有获得可用于 benchmark 的结构。")
    selected: dict[str, dict[str, Any]] = {}
    for row in rows:
        formula = str(row["formula"])
        current = selected.get(formula)
        if current is None or _record_sort_key(row) < _record_sort_key(current):
            selected[formula] = row
    if len(selected) < len(rows):
        print(f"按 formula 去重：{len(rows)} 个结构保留 {len(selected)} 个参考结构。")
    return pd.DataFrame(selected.values()).reset_index(drop=True)


def _record_sort_key(row: dict[str, Any]) -> tuple[float, str]:
    """Sort one formula's candidates by hull energy, then material ID."""
    return normalize_energy(row.get("energy_above_hull")), str(row.get("material_id", ""))


def calculate_complexity_score(
    *, n_atoms: int, n_elements: int, n_inequivalent_sites: int, crystal_system: str
) -> float:
    """Calculate the structural complexity score."""
    crystal_system = crystal_system.lower()
    if crystal_system not in CRYSTAL_SYSTEM_PENALTY:
        raise ValueError(f"无法识别的晶系：{crystal_system}")
    return float(
        math.log2(n_atoms + 1)
        + 1.5 * n_elements
        + 2.0 * math.log2(n_inequivalent_sites + 1)
        + CRYSTAL_SYSTEM_PENALTY[crystal_system]
    )


def analyze_structures(dataframe: pd.DataFrame, symprec: float = 0.01, angle_tolerance: float = 5.0) -> pd.DataFrame:
    """Filter ordered structures with recognizable symmetry and score them."""
    rows: list[dict[str, Any]] = []
    for row in dataframe.to_dict(orient="records"):
        structure = normalize_structure(row["structure"])
        if structure is None or not structure.is_ordered:
            continue
        try:
            analyzer = SpacegroupAnalyzer(structure, symprec=symprec, angle_tolerance=angle_tolerance)
            crystal_system = analyzer.get_crystal_system()
            n_inequivalent_sites = len(analyzer.get_symmetrized_structure().equivalent_sites)
            n_atoms = len(structure)
            n_elements = len(structure.composition.elements)
            complexity_score = calculate_complexity_score(
                n_atoms=n_atoms,
                n_elements=n_elements,
                n_inequivalent_sites=n_inequivalent_sites,
                crystal_system=crystal_system,
            )
        except Exception:
            continue
        rows.append(
            {
                "source": row["source"],
                "material_id": row["material_id"],
                "formula": row["formula"],
                "structure": structure,
                "complexity_score": complexity_score,
                "n_atoms": n_atoms,
                "n_elements": n_elements,
                "n_inequivalent_sites": n_inequivalent_sites,
                "crystal_system": crystal_system,
            }
        )
    if not rows:
        raise RuntimeError("没有有序且空间群可识别的结构。")
    result = pd.DataFrame(rows)
    print(f"有序且空间群可识别的结构数量：{len(result)}")
    return result


def select_structures(
    dataframe: pd.DataFrame,
    selected_levels: Sequence[str] = DEFAULT_LEVELS,
    n_per_level: int = 200,
    random_seed: int = 20260727,
) -> pd.DataFrame:
    """Assign eight percentile levels and sample the requested levels."""
    levels = tuple(level.upper() for level in selected_levels)
    valid_levels = {f"L{index}" for index in range(1, N_DIFFICULTY_LEVELS + 1)}
    invalid_levels = set(levels) - valid_levels
    if invalid_levels:
        raise ValueError(f"无效难度等级：{', '.join(sorted(invalid_levels))}")
    if n_per_level < 1:
        raise ValueError("n_per_level 必须大于 0。")

    dataframe = dataframe.copy()
    dataframe["score_percentile"] = dataframe["complexity_score"].rank(method="average", pct=True)
    bins = [index / N_DIFFICULTY_LEVELS for index in range(N_DIFFICULTY_LEVELS + 1)]
    labels = [f"L{index}" for index in range(1, N_DIFFICULTY_LEVELS + 1)]
    dataframe["difficulty"] = pd.cut(
        dataframe["score_percentile"], bins=bins, labels=labels, include_lowest=True, right=True
    )
    summary = dataframe.groupby("difficulty", observed=True).agg(
        count=("material_id", "count"),
        score_min=("complexity_score", "min"),
        score_mean=("complexity_score", "mean"),
        score_max=("complexity_score", "max"),
    )
    print("\n========== 八级候选分布 ==========")
    print(summary)

    selected_parts = []
    for level in levels:
        pool = dataframe[dataframe["difficulty"] == level].copy()
        if len(pool) < n_per_level:
            raise RuntimeError(f"{level} 候选只有 {len(pool)} 个，不足 {n_per_level} 个。")
        level_number = int(level.removeprefix("L"))
        selected = pool.sample(n=n_per_level, random_state=random_seed + level_number).copy()
        selected_parts.append(selected)
        print(
            f"{level}：从 {len(pool)} 个候选中选取 {len(selected)} 个；"
            f"分数范围 {selected['complexity_score'].min():.4f}–{selected['complexity_score'].max():.4f}"
        )
    result = pd.concat(selected_parts, ignore_index=True)
    result["difficulty"] = result["difficulty"].astype(str)
    result["complexity_score"] = result["complexity_score"].round(6)
    # 抽样后按复杂度统一排序，保证导出的 CSV 顺序稳定且便于查看。
    return result.sort_values(["complexity_score", "material_id"], kind="mergesort").reset_index(drop=True)


def split_structures_by_difficulty(
    dataframe: pd.DataFrame, levels: Sequence[str] = ("L1", "L3", "L5", "L8")
) -> pd.DataFrame:
    """按复杂度升序将所有结构尽可能平均地分到四个难度文件。"""
    levels = tuple(level.upper() for level in levels)
    if len(levels) != 4:
        raise ValueError("自动难度划分必须提供四个等级。")
    if len(dataframe) < len(levels):
        raise RuntimeError(f"结构数量为 {len(dataframe)}，不足以划分为 {len(levels)} 个难度文件。")

    ordered = dataframe.sort_values(["complexity_score", "material_id"], kind="mergesort").reset_index(drop=True).copy()
    base_size, remainder = divmod(len(ordered), len(levels))
    assignments: list[str] = []
    for index, level in enumerate(levels):
        assignments.extend([level] * (base_size + (1 if index < remainder else 0)))
    ordered["difficulty"] = assignments
    ordered["complexity_score"] = ordered["complexity_score"].round(6)

    counts = ordered["difficulty"].value_counts().reindex(levels, fill_value=0)
    print("\n========== 四级候选分布（CSV 自动划分） ==========")
    print(counts.to_string())
    return ordered


def export_benchmark(selected: pd.DataFrame, dataset: str, output_dir: Path, overwrite: bool = False) -> Path:
    """Write level CSV files and their corresponding reference CIF files."""
    dataset = safe_name(dataset)
    benchmark_root = output_dir / dataset
    reference_root = benchmark_root / "references"
    csv_root = benchmark_root / "csv"
    csv_root.mkdir(parents=True, exist_ok=True)

    manifest_rows: list[dict[str, Any]] = []
    for row in selected.to_dict(orient="records"):
        difficulty = safe_name(str(row["difficulty"]).upper())
        reference_path = (reference_root / difficulty / f"ref_{safe_name(str(row['formula']))}.cif").resolve()
        reference_path.parent.mkdir(parents=True, exist_ok=True)
        cif_string = str(CifWriter(row["structure"])).rstrip() + "\n"
        if reference_path.exists() and not overwrite and reference_path.read_text(encoding="utf-8") != cif_string:
            raise FileExistsError(f"参考结构已存在且内容不同：{reference_path}")
        if overwrite or not reference_path.exists():
            reference_path.write_text(cif_string, encoding="utf-8")
        manifest_rows.append(
            {
                "source": row["source"],
                "material_id": row["material_id"],
                "formula": row["formula"],
                "reference_cif": str(reference_path),
                "difficulty": difficulty,
                "complexity_score": row["complexity_score"],
                "n_atoms": row["n_atoms"],
                "n_elements": row["n_elements"],
                "n_inequivalent_sites": row["n_inequivalent_sites"],
                "crystal_system": row["crystal_system"],
            }
        )

    result = pd.DataFrame(manifest_rows, columns=list(CSV_COLUMNS))  # type: ignore[call-overload]
    for level, level_rows in result.groupby("difficulty", sort=False):
        csv_path = csv_root / f"{level}.csv"
        if csv_path.exists() and not overwrite:
            raise FileExistsError(f"CSV 已存在；使用 --overwrite 允许覆盖：{csv_path}")
        level_rows.to_csv(csv_path, index=False, encoding="utf-8-sig")
    print(f"参考结构：{reference_root.resolve()}")
    print(f"Benchmark CSV：{csv_root.resolve()}")
    return csv_root


def build_benchmark(
    dataframe: pd.DataFrame,
    dataset: str,
    output_dir: Path,
    selected_levels: Sequence[str] = DEFAULT_LEVELS,
    n_per_level: int = 200,
    random_seed: int = 20260727,
    symprec: float = 0.01,
    angle_tolerance: float = 5.0,
    overwrite: bool = False,
    dry_run: bool = False,
) -> pd.DataFrame:
    """Run shared analysis and selection, then optionally export the benchmark."""
    analyzed = analyze_structures(dataframe, symprec=symprec, angle_tolerance=angle_tolerance)
    selected = select_structures(
        analyzed, selected_levels=selected_levels, n_per_level=n_per_level, random_seed=random_seed
    )
    if dry_run:
        print(f"DRY RUN：已选中 {len(selected)} 个结构，不写入文件。")
    else:
        export_benchmark(selected, dataset=dataset, output_dir=output_dir, overwrite=overwrite)
    return selected


def build_balanced_levels(
    dataframe: pd.DataFrame,
    dataset: str,
    output_dir: Path,
    symprec: float = 0.01,
    angle_tolerance: float = 5.0,
    overwrite: bool = False,
    dry_run: bool = False,
) -> pd.DataFrame:
    """Analyze structures and export all rows in four balanced difficulty files."""
    analyzed = analyze_structures(dataframe, symprec=symprec, angle_tolerance=angle_tolerance)
    selected = split_structures_by_difficulty(analyzed)
    if dry_run:
        print(f"DRY RUN：已按四级难度划分 {len(selected)} 个结构，不写入文件。")
    else:
        export_benchmark(selected, dataset=dataset, output_dir=output_dir, overwrite=overwrite)
    return selected
