"""Build reproducible benchmark subsets from Materials Project or CSV structures."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import pandas as pd
from pymatgen.core import Composition, Structure
from pymatgen.io.cif import CifWriter
from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

N_DIFFICULTY_LEVELS = 8
DEFAULT_LEVELS = ("L1", "L3", "L5", "L8")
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
    "system_id",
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


def chunked(values: Sequence[str], size: int) -> Iterable[Sequence[str]]:
    """Yield fixed-size slices from a sequence."""
    for start in range(0, len(values), size):
        yield values[start : start + size]


def normalize_material_id(value: Any) -> str:
    """Convert an MPID-like value to a plain string."""
    return str(value.string) if hasattr(value, "string") else str(value)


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


def fetch_from_mp(api_key: str, batch_size: int = 250, limit: int | None = None, timeout: int = 180) -> pd.DataFrame:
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

        batches = list(chunked(material_ids, batch_size))
        for batch_index, batch_ids in enumerate(batches, start=1):
            print(f"获取结构批次 {batch_index}/{len(batches)}，ID 数量：{len(batch_ids)}")
            try:
                structure_docs = mpr.materials.summary.search(
                    material_ids=list(batch_ids),
                    deprecated=False,
                    fields=["material_id", "structure"],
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
                rows.append(
                    {
                        "source": "Materials Project",
                        "material_id": material_id,
                        "formula": structure.composition.reduced_formula,
                        "structure": structure,
                    }
                )
    return _records_dataframe(rows)


def read_from_csv(path: Path, limit: int | None = None) -> pd.DataFrame:
    """Read structures from a CSV containing formula and cif_string."""
    dataframe = pd.read_csv(path, encoding="utf-8-sig", nrows=limit)
    missing = {"formula", "cif_string"} - set(dataframe.columns)
    if missing:
        raise ValueError(f"{path} 缺少必要列：{', '.join(sorted(missing))}")

    rows: list[dict[str, Any]] = []
    for row_number, item in enumerate(dataframe.itertuples(index=False), start=2):
        formula = str(item.formula).strip()
        cif_string = str(item.cif_string)
        material_id = str(getattr(item, "material_id", f"row-{row_number - 1:06d}")).strip()
        source = str(getattr(item, "source", "CSV")).strip() or "CSV"
        try:
            structure = Structure.from_str(cif_string, fmt="cif")
            expected = Composition(formula).reduced_composition
        except Exception as error:
            raise ValueError(f"{path}:{row_number} 的化学式或 CIF 无效：{error}") from error
        actual = structure.composition.reduced_composition
        if expected != actual:
            raise ValueError(
                f"{path}:{row_number} 的组成不一致：CSV={expected.reduced_formula}，CIF={actual.reduced_formula}"
            )
        rows.append({"source": source, "material_id": material_id, "formula": formula, "structure": structure})
    return _records_dataframe(rows)


def _records_dataframe(rows: list[dict[str, Any]]) -> pd.DataFrame:
    if not rows:
        raise RuntimeError("没有获得可用于 benchmark 的结构。")
    return pd.DataFrame(rows).drop_duplicates(subset=["source", "material_id"], keep="first").reset_index(drop=True)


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
    for item in dataframe.itertuples(index=False):
        structure = normalize_structure(item.structure)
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
                "source": item.source,
                "material_id": item.material_id,
                "formula": item.formula,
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
    return result


def safe_name(value: str) -> str:
    """Return a stable path-safe component."""
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip()).strip("._-")
    if not name:
        raise ValueError(f"无法从 {value!r} 生成安全名称。")
    return name


def export_benchmark(selected: pd.DataFrame, dataset: str, output_dir: Path, overwrite: bool = False) -> Path:
    """Write level CSV files and their corresponding reference CIF files."""
    dataset = safe_name(dataset)
    benchmark_root = output_dir / dataset
    reference_root = benchmark_root / "references"
    csv_root = benchmark_root / "csv"
    csv_root.mkdir(parents=True, exist_ok=True)

    manifest_rows: list[dict[str, Any]] = []
    for item in selected.itertuples(index=False):
        source_name = safe_name(str(item.source).lower().replace(" ", "_"))
        material_name = safe_name(str(item.material_id))
        system_id = f"{source_name}-{material_name}"
        difficulty = safe_name(str(item.difficulty).upper())
        reference_path = reference_root / difficulty / f"{system_id}.cif"
        reference_path.parent.mkdir(parents=True, exist_ok=True)
        cif_string = str(CifWriter(item.structure)).rstrip() + "\n"
        if reference_path.exists() and not overwrite and reference_path.read_text(encoding="utf-8") != cif_string:
            raise FileExistsError(f"参考结构已存在且内容不同：{reference_path}")
        if overwrite or not reference_path.exists():
            reference_path.write_text(cif_string, encoding="utf-8")
        manifest_rows.append(
            {
                "system_id": system_id,
                "source": item.source,
                "material_id": item.material_id,
                "formula": item.formula,
                "reference_cif": str(reference_path),
                "difficulty": difficulty,
                "complexity_score": item.complexity_score,
                "n_atoms": item.n_atoms,
                "n_elements": item.n_elements,
                "n_inequivalent_sites": item.n_inequivalent_sites,
                "crystal_system": item.crystal_system,
            }
        )

    result = pd.DataFrame(manifest_rows, columns=CSV_COLUMNS)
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
