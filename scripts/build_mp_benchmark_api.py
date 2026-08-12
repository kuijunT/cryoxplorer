from __future__ import annotations

import csv
import math
import os
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pandas as pd
from mp_api.client import MPRester
from pymatgen.core import Structure
from pymatgen.io.cif import CifWriter
from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

# ============================================================
# 1. 配置
# ============================================================

OUTPUT_DIR = Path("data/candidates/")
DATA_SOURCE = "Materials Project"
N_DIFFICULTY_LEVELS = 8
SELECTED_LEVELS = ("L1", "L3", "L5", "L8")
N_PER_LEVEL = 200
RANDOM_SEED = 20260727

# 单次提交给 material_ids 参数的 ID 数量。
# 如果出现 URI 太长，可以调小到 100。
BATCH_SIZE = 250
SYMPREC = 0.01
ANGLE_TOLERANCE = 5.0
CRYSTAL_SYSTEM_PENALTY = {
    "cubic": 0.0,
    "hexagonal": 1.0,
    "tetragonal": 1.0,
    "trigonal": 1.0,
    "orthorhombic": 2.0,
    "monoclinic": 3.0,
    "triclinic": 4.0,
}


# ============================================================
# 2. 通用辅助函数
# ============================================================


def chunked(values: list[str], size: int) -> Iterable[list[str]]:
    """将 ID 列表分批。"""
    for start in range(0, len(values), size):
        yield values[start : start + size]


def normalize_material_id(value: Any) -> str:
    """将 MPID 或字符串统一转成普通字符串。"""
    if hasattr(value, "string"):
        return str(value.string)
    return str(value)


def normalize_structure(value: Any) -> Structure | None:
    """兼容 Structure 对象和 Structure 字典。"""
    if isinstance(value, Structure):
        return value
    if isinstance(value, dict):
        try:
            return Structure.from_dict(value)
        except Exception:
            return None
    return None


def calculate_complexity_score(
    *, n_atoms: int, n_elements: int, n_inequivalent_sites: int, crystal_system: str
) -> float:
    """计算结构复杂度分数。"""
    crystal_system = crystal_system.lower()
    if crystal_system not in CRYSTAL_SYSTEM_PENALTY:
        raise ValueError(f"无法识别的晶系：{crystal_system}")
    symmetry_penalty = CRYSTAL_SYSTEM_PENALTY[crystal_system]
    return float(
        math.log2(n_atoms + 1) + 1.5 * n_elements + 2.0 * math.log2(n_inequivalent_sites + 1) + symmetry_penalty
    )


# ============================================================
# 3. 获取 Materials Project 中全部有效材料 ID
# ============================================================


def fetch_mp_material_ids(mpr: MPRester) -> list[str]:
    """
    从 Materials Project Summary API 获取全部未弃用的
    material_id。

    这里只请求 material_id，结构在后续步骤中分批下载。
    """

    print("正在获取 Materials Project 中未弃用的 material_id……")
    documents = mpr.materials.summary.search(
        deprecated=False, all_fields=False, fields=["material_id"], chunk_size=1000
    )
    material_ids = {
        normalize_material_id(document.material_id if not isinstance(document, dict) else document["material_id"])
        for document in documents
    }
    result = sorted(material_ids)
    print(f"Materials Project 有效材料 ID 数量：{len(result)}")
    return result


# ============================================================
# 4. 获取结构并计算复杂度
# ============================================================


def analyze_api_structures(mpr: MPRester, material_ids: list[str]) -> pd.DataFrame:
    """
    从 MP API 分批获取 Structure，
    筛选有序且空间群可识别的结构，并计算复杂度。
    """

    rows: list[dict[str, Any]] = []
    batches = list(chunked(material_ids, BATCH_SIZE))

    for batch_index, batch_ids in enumerate(batches, start=1):
        print(f"结构分析批次 {batch_index}/{len(batches)}，ID 数量：{len(batch_ids)}")

        try:
            documents = mpr.materials.summary.search(
                material_ids=batch_ids, deprecated=False, fields=["material_id", "structure"], chunk_size=len(batch_ids)
            )

        except Exception as error:
            print(f"[批次失败] {type(error).__name__}: {error}")
            continue

        for document in documents:
            material_id = normalize_material_id(document.material_id)
            structure = normalize_structure(document.structure)
            if structure is None:
                continue

            # 第一版只考虑有序结构
            if not structure.is_ordered:
                continue

            try:
                analyzer = SpacegroupAnalyzer(structure, symprec=SYMPREC, angle_tolerance=ANGLE_TOLERANCE)
                symmetrized = analyzer.get_symmetrized_structure()
                crystal_system = analyzer.get_crystal_system()
                n_inequivalent_sites = len(symmetrized.equivalent_sites)
                n_atoms = len(structure)
                n_elements = len(structure.composition.elements)
                complexity_score = calculate_complexity_score(
                    n_atoms=n_atoms,
                    n_elements=n_elements,
                    n_inequivalent_sites=n_inequivalent_sites,
                    crystal_system=crystal_system,
                )
            except Exception:
                # 空间群或对称性无法识别
                continue

            rows.append(
                {
                    "material_id": material_id,
                    "complexity_score": complexity_score,
                    "n_atoms": n_atoms,
                    "n_elements": n_elements,
                    "n_inequivalent_sites": n_inequivalent_sites,
                    "crystal_system": crystal_system,
                }
            )

    dataframe = pd.DataFrame(rows)
    if dataframe.empty:
        raise RuntimeError("没有获得可用于 Benchmark 的结构。")
    dataframe = dataframe.drop_duplicates(subset=["material_id"], keep="first").reset_index(drop=True)
    print(f"有序、空间群可识别且具有描述的结构数量：{len(dataframe)}")
    return dataframe


# ============================================================
# 5. 划分 8 级并选择 L1、L3、L5、L8
# ============================================================


def select_benchmark_structures(dataframe: pd.DataFrame) -> pd.DataFrame:
    """按复杂度百分位划分八级并抽样。"""
    dataframe = dataframe.copy()

    # 相同复杂度分数获得相同百分位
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

    selected_parts: list[pd.DataFrame] = []

    for level in SELECTED_LEVELS:
        pool = dataframe[dataframe["difficulty"] == level].copy()
        if len(pool) < N_PER_LEVEL:
            raise RuntimeError(f"{level} 候选只有 {len(pool)} 个，不足 {N_PER_LEVEL} 个。")
        level_number = int(level.removeprefix("L"))
        selected = pool.sample(n=N_PER_LEVEL, random_state=RANDOM_SEED + level_number).copy()
        selected_parts.append(selected)

        print(
            f"{level}："
            f"从 {len(pool)} 个候选中选取 "
            f"{len(selected)} 个；"
            f"分数范围 "
            f"{selected['complexity_score'].min():.4f}"
            "–"
            f"{selected['complexity_score'].max():.4f}"
        )

    result = pd.concat(selected_parts, ignore_index=True)
    result["difficulty"] = result["difficulty"].astype(str)
    result["complexity_score"] = result["complexity_score"].round(6)
    return result


# ============================================================
# 6. 获取最终 800 个结构
# ============================================================


def fetch_selected_structures(mpr: MPRester, material_ids: list[str]) -> dict[str, Structure]:
    """获取最终选中材料的 Structure。"""
    structures: dict[str, Structure] = {}
    batches = list(chunked(material_ids, BATCH_SIZE))

    for batch_index, batch_ids in enumerate(batches, start=1):
        print(f"获取最终数据：{batch_index}/{len(batches)}")
        structure_docs = mpr.materials.summary.search(
            material_ids=batch_ids, deprecated=False, fields=["material_id", "structure"], chunk_size=len(batch_ids)
        )

        for document in structure_docs:
            material_id = normalize_material_id(document.material_id)
            structure = normalize_structure(document.structure)
            if structure is not None:
                structures[material_id] = structure

    missing_structures = set(material_ids) - set(structures)
    if missing_structures:
        raise RuntimeError("以下材料未能获取 Structure：\n" + "\n".join(sorted(missing_structures)))
    return structures


# ============================================================
# 7. 输出四个 CSV
# ============================================================


def export_level_csvs(selected: pd.DataFrame, structures: dict[str, Structure]) -> None:
    """输出包含 MP ID、化学式、CIF 和来源的分级 CSV。"""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    for level in SELECTED_LEVELS:
        level_data = selected[selected["difficulty"] == level]

        rows: list[dict[str, str]] = []

        for item in level_data.itertuples(index=False):
            material_id = item.material_id
            structure = structures[material_id]

            rows.append(
                {
                    "material_id": material_id,
                    "formula": structure.composition.reduced_formula,
                    "cif_string": str(CifWriter(structure)),
                    "source": DATA_SOURCE,
                }
            )

        output_file = OUTPUT_DIR / f"{level}.csv"

        pd.DataFrame(rows, columns=["material_id", "formula", "cif_string", "source"]).to_csv(
            output_file, index=False, encoding="utf-8-sig", quoting=csv.QUOTE_ALL
        )

        print(f"{level}：保存 {len(rows)} 条 → {output_file.resolve()}")


# ============================================================
# 8. 主程序
# ============================================================


def main() -> None:
    api_key = "yIlkmlmZVsnZcy0qwefH14kAcpYUo2Z0"

    if not api_key:
        raise RuntimeError("未设置 MP_API_KEY 环境变量。")

    with MPRester(api_key, timeout=180) as mpr:
        # 1. 获取 Materials Project 中全部未弃用材料
        material_ids = fetch_mp_material_ids(mpr)

        # 2. 从 API 获取结构并计算复杂度
        candidates = analyze_api_structures(mpr=mpr, material_ids=material_ids)

        # 3. 划分八级并选择 800 个
        selected = select_benchmark_structures(candidates)
        selected_ids = selected["material_id"].tolist()

        # 4. 获取最终结构
        structures = fetch_selected_structures(mpr=mpr, material_ids=selected_ids)

    # 5. 输出四个 CSV
    export_level_csvs(selected=selected, structures=structures)

    print("\n完成：L1、L3、L5、L8 各 200 个结构。")


if __name__ == "__main__":
    main()
