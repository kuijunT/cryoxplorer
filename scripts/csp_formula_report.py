"""Formula-first interpretation of saved CSP matches; no candidate matching is repeated."""

from __future__ import annotations

import hashlib
import json
import warnings
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from analyze_csp import LEVELS
from pymatgen.symmetry.analyzer import SpacegroupAnalyzer
from scipy.stats import mannwhitneyu, spearmanr

from cryoxplorer.datasets.schema import normalize_formula
from cryoxplorer.evaluation.matching import load_structure
from cryoxplorer.records import candidate_records, digest


def classify_formula(endpoints):
    """A geometric hit needs a parseable relaxed structure, not optimizer convergence."""
    valid = endpoints[endpoints.evaluation.eq("evaluated") & endpoints.match_default.notna()]
    if valid.match_default.eq(True).any():
        return "success"
    # Expected INVALID outcomes without an endpoint are optimization failures, not parser errors.
    unexpected = endpoints[~endpoints.evaluation.isin(["evaluated", "missing_structure"])]
    missing_expected = endpoints.evaluation.eq("missing_structure") & ~endpoints.status.eq("INVALID")
    if len(unexpected) or missing_expected.any() or not len(valid):
        return "data_unavailable"
    return "no_match"


def reference_features(path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        structure = load_structure(Path(path))
    analyzer = SpacegroupAnalyzer(structure, symprec=0.01, angle_tolerance=5)
    primitive = analyzer.get_primitive_standard_structure()
    loose_primitive = SpacegroupAnalyzer(structure, symprec=0.1, angle_tolerance=5).get_primitive_standard_structure()
    fractions = np.array(list(structure.composition.fractional_composition.values()))
    niggli = primitive.get_reduced_structure(reduction_algo="niggli")
    return {
        "primitive_atoms": len(primitive),
        "primitive_atoms_symprec010": len(loose_primitive),
        "reference_cell_atoms": len(structure),
        "elements": len(structure.composition),
        "composition_entropy_bits": float(-np.sum(fractions * np.log2(fractions))),
        "inequivalent_sites": len(analyzer.get_symmetrized_structure().equivalent_indices),
        "spacegroup": analyzer.get_space_group_number(),
        "crystal_system": analyzer.get_crystal_system(),
        "symmetry_operations": len(analyzer.get_point_group_operations()),
        "primitive_niggli_axis_ratio": max(niggli.lattice.abc) / min(niggli.lattice.abc),
    }


def descriptor_diversity(group):
    """Coverage proxy; these categories are not unique crystal structure equivalence classes."""
    valid = group.dropna(subset=["n_atoms", "spacegroup_001", "inequivalent_sites"])
    if not len(valid):
        return {"descriptor_categories": 0, "spacegroups": 0, "effective_categories": np.nan}
    counts = valid.groupby(["n_atoms", "spacegroup_001", "inequivalent_sites"]).size()
    p = counts.to_numpy() / counts.sum()
    return {
        "descriptor_categories": len(counts),
        "spacegroups": valid.spacegroup_001.nunique(),
        "effective_categories": float(np.exp(-np.sum(p * np.log(p)))),
    }


def build_formula_features(inventory, data):
    grouped = data.groupby(["level", "formula"], sort=False)
    rows = []
    for meta in inventory.itertuples():
        group = grouped.get_group((meta.level, meta.formula))
        generated, endpoints = group[group.stage.eq("generated")], group[group.stage.eq("relaxed")]
        valid = endpoints[endpoints.evaluation.eq("evaluated") & endpoints.match_default.notna()]
        hits = valid[valid.match_default.eq(True)]
        converged = valid[valid.status.eq("CONVERGED")]
        converged_hits = converged[converged.match_default.eq(True)]
        row = {
            "level": meta.level,
            "formula": meta.formula,
            "material_id": meta.material_id,
            "reference_cif": meta.reference_cif,
            "complexity_score": meta.complexity_score,
            "outcome": classify_formula(endpoints),
            "converged_success": bool(len(converged_hits)),
            "endpoint_matches": len(hits),
            "converged_matches": len(converged_hits),
            "generated_count": len(generated),
            "endpoint_evaluated": len(valid),
            "missing_endpoints": int(endpoints.evaluation.eq("missing_structure").sum()),
            "candidate_evaluation_errors": int((~endpoints.evaluation.isin(["evaluated", "missing_structure"])).sum()),
            "converged_count": len(converged),
            "convergence_pct": 100 * len(converged) / len(generated),
            "generated_success": bool(generated.match_default.eq(True).any()),
            "loose_success": bool(valid.match_loose.eq(True).any()),
            "converged_loose_success": bool(converged.match_loose.eq(True).any()),
            "endpoint_volume_error_median": (valid.volume_ratio - 1).abs().median(),
            "median_generated_atoms": generated.n_atoms.median(),
        }
        row.update(reference_features(meta.reference_cif))
        for label, structures in [("generation", generated), ("endpoint", valid), ("converged", converged)]:
            row.update({f"{label}_{key}": value for key, value in descriptor_diversity(structures).items()})
        aligned = (
            group[group.evaluation.eq("evaluated")]
            .pivot(index="candidate_id", columns="stage", values="match_default")
            .dropna()
        )
        row["paired_gained"] = int((aligned.generated.eq(False) & aligned.relaxed.eq(True)).sum())
        row["paired_lost"] = int((aligned.generated.eq(True) & aligned.relaxed.eq(False)).sum())
        row["paired_count"] = len(aligned)
        if len(hits):
            representative = hits.sort_values(["status", "enthalpy_per_atom_ev", "candidate_id"]).iloc[0]
            row.update(
                hit_candidate_id=representative.candidate_id,
                hit_status=representative.status,
                hit_volume_ratio=representative.volume_ratio,
                hit_spacegroup=representative.spacegroup_001,
                hit_atoms=representative.n_atoms,
            )
        rows.append(row)
    return pd.DataFrame(rows)


def formula_summary(features):
    rows = []
    for level in (*LEVELS, "ALL"):
        g = features[features.level.eq(level)] if level != "ALL" else features
        success = g.outcome.eq("success").sum()
        rows.append(
            {
                "level": level,
                "formula_total": len(g),
                "success": int(success),
                "no_match": int(g.outcome.eq("no_match").sum()),
                "data_unavailable": int(g.outcome.eq("data_unavailable").sum()),
                "success_pct": 100 * success / len(g),
                "converged_success": int(g.converged_success.sum()),
                "nonconverged_only_success": int((g.outcome.eq("success") & ~g.converged_success).sum()),
            }
        )
    return pd.DataFrame(rows)


def within_level_correlation(values, success, levels):
    """Rank association after removing four categorical level means; descriptive, not causal."""
    ranks = values.rank(method="average")
    x = ranks - ranks.groupby(levels).transform("mean")
    y = success.astype(float) - success.astype(float).groupby(levels).transform("mean")
    return float(np.corrcoef(x, y)[0, 1]) if x.std() > 0 and y.std() > 0 else np.nan


def audit_sources(destination, inventory, data):
    manifest = json.loads((destination / "manifest.json").read_text())
    if [source["level"] for source in manifest["sources"]] != list(LEVELS):
        raise ValueError("Only the four actual CSV levels L1/L3/L5/L8 are supported")
    csv_rows = []
    for source in manifest["sources"]:
        if digest(Path(source["csv_path"])) != source["csv_sha256"]:
            raise ValueError(f"CSV snapshot changed: {source['csv_path']}")
        if digest(Path(source["run_path"]) / "run.json") != source["run_sha256"]:
            raise ValueError(f"Run snapshot changed: {source['run_path']}")
        current = pd.read_csv(source["csv_path"])
        current["formula"] = current.formula.map(normalize_formula)
        current["level"] = source["level"]
        csv_rows.append(current)
    csv_data = pd.concat(csv_rows, ignore_index=True)
    if csv_data.formula.duplicated().any() or csv_data.material_id.duplicated().any():
        raise ValueError("Duplicate formula or material ID in the actual four CSVs")
    if set(zip(csv_data.level, csv_data.formula)) != set(zip(inventory.level, inventory.formula)):
        raise ValueError("Inventory and source CSV tasks differ")
    if data.duplicated(["level", "formula", "candidate_id", "stage"]).any():
        raise ValueError("Duplicate candidate/stage in saved matches")
    for meta in inventory.itertuples():
        if digest(Path(meta.reference_cif)) != meta.reference_sha256:
            raise ValueError(f"Reference snapshot changed: {meta.formula}")
        records = candidate_records(Path(meta.control_run) / meta.formula, verify=False)
        record_hash = hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()
        if record_hash != meta.record_set_sha256:
            raise ValueError(f"Committed records changed: {meta.formula}")
    counts = data.groupby(["level", "formula", "stage"]).size()
    for meta in inventory.itertuples():
        for stage in ("generated", "relaxed"):
            if counts.get((meta.level, meta.formula, stage), 0) != meta.records:
                raise ValueError(f"Missing saved stage rows: {meta.formula}/{stage}")
    return {
        "csv_levels": list(LEVELS),
        "csv_formula_count": len(csv_data),
        "duplicate_formulas": 0,
        "duplicate_material_ids": 0,
        "duplicate_candidate_stage_rows": 0,
        "reference_run_csv_and_record_hashes_unchanged": True,
        "stage_evaluation_counts": {
            f"{stage}/{evaluation}": int(count)
            for (stage, evaluation), count in data.groupby(["stage", "evaluation"]).size().items()
        },
    }


def quantitative_tables(features, destination):
    valid = features[features.outcome.isin(["success", "no_match"])].copy()
    valid["success"] = valid.outcome.eq("success")
    comparisons = []
    for feature, direction in [
        ("primitive_atoms", 1),
        ("inequivalent_sites", 1),
        ("elements", 1),
        ("composition_entropy_bits", 1),
        ("complexity_score", 1),
        ("symmetry_operations", -1),
        ("primitive_niggli_axis_ratio", 1),
        ("generation_effective_categories", 1),
        ("convergence_pct", -1),
        ("endpoint_volume_error_median", 1),
    ]:
        hit = valid.loc[valid.success, feature].dropna()
        miss = valid.loc[~valid.success, feature].dropna()
        correlation = spearmanr(valid[feature], valid.success, nan_policy="omit")
        # Apparent single-feature discrimination; no training or held-out predictive claim.
        auc = mannwhitneyu(direction * miss, direction * hit).statistic / (len(hit) * len(miss))
        comparisons.append(
            {
                "feature": feature,
                "success_median": hit.median(),
                "failure_median": miss.median(),
                "rho_with_success": correlation.statistic,
                "failure_auc": auc,
                "within_level_rank_correlation": within_level_correlation(valid[feature], valid.success, valid.level),
                "higher_predicts_failure": direction == 1,
                "success_n": len(hit),
                "failure_n": len(miss),
            }
        )
    comparisons = pd.DataFrame(comparisons)
    comparisons.to_csv(destination / "formula_feature_comparison.csv", index=False)
    bins = pd.cut(valid.primitive_atoms, bins=[0, 4, 8, 12, np.inf], labels=["1-4", "5-8", "9-12", "13+"])
    valid["primitive_bin"] = bins
    primitive_groups = (
        valid.groupby(["level", "primitive_bin"], observed=True)
        .agg(total=("formula", "size"), success=("success", "sum"), converged_success=("converged_success", "sum"))
        .reset_index()
    )
    primitive_groups["success_pct"] = 100 * primitive_groups.success / primitive_groups.total
    primitive_groups.to_csv(destination / "formula_primitive_groups.csv", index=False)
    groups = []
    for feature in ["elements", "inequivalent_sites", "crystal_system"]:
        g = (
            valid.groupby(["level", feature], observed=True)
            .agg(total=("formula", "size"), success=("success", "sum"))
            .reset_index()
        )
        g["feature"] = feature
        g["category"] = g[feature].astype(str)
        groups.append(g[["level", "feature", "category", "total", "success"]])
    pd.concat(groups).to_csv(destination / "formula_categories.csv", index=False)
    level_features = (
        valid.groupby("level")
        .agg(
            primitive_atoms=("primitive_atoms", "median"),
            elements=("elements", "median"),
            inequivalent_sites=("inequivalent_sites", "median"),
            converged_candidates=("converged_count", "median"),
            endpoint_candidates=("endpoint_evaluated", "median"),
            generation_categories=("generation_descriptor_categories", "median"),
            generation_effective_categories=("generation_effective_categories", "median"),
        )
        .reindex(LEVELS)
        .reset_index()
    )
    level_features.to_csv(destination / "formula_level_features.csv", index=False)
    outcomes = (
        valid.groupby(["level", "outcome"])
        .agg(
            formulas=("formula", "size"),
            primitive_atoms=("primitive_atoms", "median"),
            inequivalent_sites=("inequivalent_sites", "median"),
            elements=("elements", "median"),
            convergence_pct=("convergence_pct", "median"),
            effective_categories=("generation_effective_categories", "median"),
        )
        .reset_index()
    )
    outcomes.to_csv(destination / "formula_level_outcomes.csv", index=False)
    return comparisons, primitive_groups, level_features


def formula_figures(destination, summary, primitive_groups, data):
    target = destination / "figures"

    def save(fig, name):
        fig.tight_layout()
        for suffix in ("png", "svg"):
            fig.savefig(target / f"{name}.{suffix}", dpi=180, bbox_inches="tight")
        plt.close(fig)

    main = summary[summary.level.ne("ALL")].set_index("level").reindex(LEVELS)
    fig, ax = plt.subplots(figsize=(9, 4.6))
    bottom = np.zeros(4)
    for key, label, color in [
        ("converged_success", "Hit with a converged candidate", "#27856b"),
        ("nonconverged_only_success", "Geometric hit; nonconverged only", "#8cc8ad"),
        ("no_match", "No geometric hit in available endpoints", "#c4cad2"),
        ("data_unavailable", "Data unavailable", "#d59054"),
    ]:
        heights = 100 * main[key] / main.formula_total
        ax.bar(LEVELS, heights, bottom=bottom, color=color, label=label, width=0.6)
        for i, (height, count) in enumerate(zip(heights, main[key], strict=True)):
            if count:
                ax.text(i, bottom[i] + height / 2, str(count), ha="center", va="center", fontsize=11)
        bottom += heights.to_numpy()
    for i, row in enumerate(main.itertuples()):
        ax.text(i, 102, f"{row.success}/{row.formula_total} = {row.success_pct:.2f}%", ha="center", weight="bold")
    ax.set(ylabel="Formula fraction (%)", ylim=(0, 110), title="Formula recovery after relaxation: any valid endpoint")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2, fontsize=9)
    save(fig, "formula_01_success")

    grouped = primitive_groups.groupby("primitive_bin", observed=True)[["total", "success", "converged_success"]].sum()
    fig, ax = plt.subplots(figsize=(8, 4))
    x = np.arange(len(grouped))
    ax.bar(x - 0.18, 100 * grouped.success / grouped.total, 0.35, label="Any valid endpoint", color="#537cba")
    ax.bar(x + 0.18, 100 * grouped.converged_success / grouped.total, 0.35, label="Converged endpoint", color="#27856b")
    for index, row in enumerate(grouped.itertuples()):
        ax.text(index - 0.18, 100 * row.success / row.total + 2, f"{row.success}/{row.total}", ha="center", fontsize=9)
    ax.set(
        xticks=x,
        xticklabels=grouped.index,
        xlabel="Atoms in standardized MP primitive cell",
        ylabel="Formula success (%)",
        ylim=(0, 110),
        title="Primitive-cell size separates recovery outcomes",
    )
    ax.legend()
    save(fig, "formula_02_primitive_size")

    generated = data[data.stage.eq("generated")].copy()
    generated["size"] = pd.cut(
        generated.n_atoms, bins=[0, 4, 8, 16, 32, np.inf], labels=["1-4", "5-8", "9-16", "17-32", "33+"]
    )
    generated["converged"] = generated.status.eq("CONVERGED")
    size = generated.groupby("size", observed=True).agg(total=("candidate_id", "size"), converged=("converged", "sum"))
    fig, ax = plt.subplots(figsize=(8, 4))
    rate = 100 * size.converged / size.total
    ax.bar(size.index.astype(str), rate, color="#b17b52")
    for index, (value, row) in enumerate(zip(rate, size.itertuples(), strict=True)):
        ax.text(index, value + 1, f"{value:.3f}%\n{row.converged}/{row.total}", ha="center", fontsize=9)
    ax.set(
        xlabel="Atoms in generated candidate cell",
        ylabel="Convergence (%)",
        ylim=(0, 105),
        title="Optimization coverage collapses for large candidate cells",
    )
    save(fig, "formula_03_convergence")


def case_table(features, data, destination):
    names = [
        "Cr3Ga",
        "Tb4Al",
        "ThB12",
        "LiMgSnPt",
        "Ge3N4",
        "Au2ErSi2",
        "Li2NiO2",
        "K2NaAlF6",
        "Ba3ZnN2O",
        "Ba2BiSbO6",
        "Co3F6O6Sb4",
        "RbLi3S2O9",
    ]
    rows = []
    for name in names:
        meta = features[features.formula.eq(name)].iloc[0]
        g = data[data.formula.eq(name)]
        endpoints = g[g.stage.eq("relaxed") & g.evaluation.eq("evaluated")].sort_values("enthalpy_per_atom_ev")
        hits = endpoints[endpoints.match_default.eq(True)]
        representative = hits.iloc[0] if len(hits) else endpoints.iloc[0]
        row = meta.to_dict()
        row.update(
            representative_id=representative.candidate_id,
            representative_status=representative.status,
            representative_path=representative.path,
            representative_atoms=representative.n_atoms,
            representative_sg=representative.spacegroup_001,
            representative_volume_ratio=representative.volume_ratio,
        )
        for stage, subset in [
            ("generated", g[g.stage.eq("generated")]),
            ("converged", endpoints[endpoints.status.eq("CONVERGED")]),
        ]:
            row[f"{stage}_atom_distribution"] = ";".join(
                f"{int(n)}:{count}" for n, count in subset.n_atoms.value_counts().sort_index().items()
            )
        rows.append(row)
    cases = pd.DataFrame(rows)
    cases.to_csv(destination / "formula_cases.csv", index=False)
    return cases


def write_formula_report(
    destination, features, summary, comparisons, primitive_groups, level_features, cases, audit, data, table
):
    summary_table = summary.rename(
        columns={
            "level": "等级",
            "formula_total": "formula 总数",
            "success": "匹配成功",
            "no_match": "未匹配",
            "data_unavailable": "数据异常/未知",
            "success_pct": "成功率%",
            "converged_success": "其中有收敛命中",
            "nonconverged_only_success": "仅未收敛终态命中",
        }
    )
    primitive_total = primitive_groups.groupby("primitive_bin", observed=True)[
        ["total", "success", "converged_success"]
    ].sum()
    primitive_total["success_pct"] = 100 * primitive_total.success / primitive_total.total
    feature_names = {
        "primitive_atoms": "MP原胞原子数",
        "inequivalent_sites": "不等价位点数",
        "elements": "元素种类数",
        "composition_entropy_bits": "组成熵(bits)",
        "complexity_score": "已有复杂度分数",
        "symmetry_operations": "点群操作数",
        "primitive_niggli_axis_ratio": "原胞约化基矢长度比",
        "generation_effective_categories": "生成描述符有效类别数",
        "convergence_pct": "候选收敛率",
        "endpoint_volume_error_median": "终态相对体积绝对误差",
    }
    comparison_table = comparisons.copy()
    comparison_table["feature"] = comparison_table.feature.map(feature_names)
    comparison_table = comparison_table.rename(
        columns={
            "feature": "特征",
            "success_median": "成功中位数",
            "failure_median": "未匹配中位数",
            "rho_with_success": "总体Spearmanρ",
            "failure_auc": "区分未匹配AUC",
            "within_level_rank_correlation": "去等级均值后秩相关",
        }
    )
    keys = ["特征", "成功中位数", "未匹配中位数", "总体Spearmanρ", "去等级均值后秩相关", "区分未匹配AUC"]
    main_features = [
        "MP原胞原子数",
        "不等价位点数",
        "元素种类数",
        "已有复杂度分数",
        "点群操作数",
        "候选收敛率",
        "终态相对体积绝对误差",
    ]
    comparison_table = comparison_table[comparison_table["特征"].isin(main_features)]
    categories = pd.read_csv(destination / "formula_categories.csv")
    element_table = categories[categories.feature.eq("elements")].copy()
    element_table["成功/总数"] = element_table.success.astype(str) + "/" + element_table.total.astype(str)
    element_table = element_table.pivot(index="level", columns="category", values="成功/总数").reindex(LEVELS)
    l3_elements = element_table.loc["L3"]
    l3_element_summary = "、".join(l3_elements.reindex(["2", "3", "4"]).astype(str))
    cases_table = cases[
        [
            "level",
            "formula",
            "material_id",
            "primitive_atoms",
            "elements",
            "spacegroup",
            "endpoint_matches",
            "converged_matches",
            "endpoint_evaluated",
            "converged_count",
        ]
    ]
    cases_table = cases_table.rename(
        columns={
            "level": "等级",
            "primitive_atoms": "原胞原子数",
            "elements": "元素数",
            "spacegroup": "MP空间群",
            "endpoint_matches": "终态命中",
            "converged_matches": "收敛命中",
            "endpoint_evaluated": "可评价终态",
            "converged_count": "收敛候选",
        }
    )
    failures_l1 = ", ".join(features.loc[features.level.eq("L1") & features.outcome.eq("no_match"), "formula"])
    l8_success = ", ".join(features.loc[features.level.eq("L8") & features.outcome.eq("success"), "formula"])
    stable = features.primitive_atoms.eq(features.primitive_atoms_symprec010).sum()
    geometric_lost = features.loc[features.generated_success & ~features.outcome.eq("success"), "formula"].tolist()
    total = summary[summary.level.eq("ALL")].iloc[0]
    feature_index = comparisons.set_index("feature")
    outcome_features = pd.read_csv(destination / "formula_level_outcomes.csv").set_index(["level", "outcome"])
    l8_hit, l8_miss = outcome_features.loc[("L8", "success")], outcome_features.loc[("L8", "no_match")]
    case_index = cases.set_index("formula")

    def case_line(name):
        c = case_index.loc[name]
        return (
            f"**{name}（{c.material_id}）**：MP 原胞 {c.primitive_atoms} 原子、{c.elements} 种元素、"
            f"空间群 {c.spacegroup}，{c.inequivalent_sites} 个不等价位点。"
            f"{c.endpoint_evaluated} 个可评价终态中 {c.endpoint_matches} 个默认命中；"
            f"{c.converged_count} 个收敛候选中 {c.converged_matches} 个命中。"
        )

    body = f"""# CSP 四等级 formula 找回分析：成功多少，差异来自哪里？

数据快照：2026-11-02。仅使用实际存在的 **L1、L3、L5、L8** 四个 CSV 及其已固定运行；不插值、不推测其它等级。

## 1. 总体结果：四个等级分别成功多少 formula？

**L1 成功 43/45，L3 成功 26/45，L5 成功 14/44，L8 成功 6/44。** 总计 **{total.success}/178（{
        total.success_pct:.2f}%）**。

本报告按本次要求，以 **至少一个弛豫后的有效候选终态与指定 MP 参考匹配** 判定 formula 的几何预测成功。
`NONCONVERGED` 终态只要结构可解析、匹配可正常完成，也参与该几何判定；是否收敛另列，不能把几何找回与优化完成混为一谈。
旧报告的 42/24/5/0 是“至少一个 **收敛** 候选命中”，属于更严格的交付指标，不是本次“任一弛豫后结构命中”的主口径。

{table(summary_table)}

表中“未匹配”表示本次预算内所有可评价终态均未命中，**不表示缺失终态也经过匹配**。数据异常/未知单列，不算真正未匹配。成功率分母始终为该 CSV 的 formula 总数。

![四等级 formula 成功数和收敛状态](figures/formula_01_success.png)

图中绿色两部分之和是主成功数；深绿色是有收敛命中的子集。**L8 的 6 个成功全部来自未收敛终态，当前没有收敛命中**。
未收敛几何命中不保证继续优化后仍保持匹配；没有后续轨迹或受控复算，不能宣称这些候选最终必然成功。

数据核查：四个 CSV 的规范化 formula 和 MP ID 均无重复，178 个任务与清单一一对应；178,000 个候选的阶段/ID 无重复、无漏行。参考 CIF、CSV、显式运行及提交记录集合哈希与既有结果一致。
已保存结果中无结构解析、参考解析或匹配器异常；1,418 个 `INVALID` 候选没有可评价终态，逐条保留于 `issues.csv`，未伪造匹配标签。每个 formula 都有可评价终态，因此本次 formula 数据异常数为 0。CeCu3Mn4O12 有 983 个未收敛终态，故在新口径下可作几何评价，结果未匹配。

## 2. 等级差异：为什么 L1 较高，L8 较低？

### 2.1 首要变化是原胞规模和内部构型复杂度，不能只看元素数

以下均为 **每个 formula 的中位数**，每个材料权重相同。原胞原子数由 MP CIF 重新标准化计算，不直接沿用文件晶胞位点数。

{
        table(
            level_features.rename(
                columns={
                    "level": "等级",
                    "primitive_atoms": "原胞原子数",
                    "elements": "元素数",
                    "inequivalent_sites": "不等价位点",
                    "converged_candidates": "收敛候选数",
                    "endpoint_candidates": "可评价终态数",
                    "generation_categories": "生成描述符类别数",
                    "generation_effective_categories": "生成有效类别数",
                }
            )
        )
    }

**L1 的优势是小原胞和较少内部位点需要同时排对。** 其原胞中位数为 4 原子、不等价位点中位数为 2，且每 formula 的收敛候选中位数为 439。
L1 的两个未匹配 formula 是 **{
        failures_l1
    }**；二者都是高对称立方结构，却分别有 8、10 个原胞原子。这直接反驳“空间群高就一定容易”的解释。

**L3 的下降集中在大原胞材料，并非所有多元组成。** L3 中原胞 ≥12 原子的 15 个 formula 在主口径下均未找回；相反，三个四元 formula LiMgSnPt、CrFeCoSi、LiMgSnAu 全部成功，它们的原胞都是 4 原子。
L3 二元/三元/四元组分别成功 {l3_element_summary}，说明元素种类不是单独有效的难度排序，原胞规模与具体位点排列更有区分力。

**L5 更像“有接近结构，但难以在有限预算下稳定完成”的阶段。** 主口径成功 14 个，只有 5 个有收敛命中，另 9 个只有未收敛命中。
其原胞中位数增至 10 原子、不等价位点增至 4；与 L1 同样是每 formula 1000 次尝试，却只有中位数 129 个候选收敛。
因此 L5 的劣化同时包含找不到参考等价类和找到了却未收敛两种问题，不能只归咎于采样数量。

**L8 的问题最集中：规模更大、内部位点更多，且几何命中没有转化为收敛结果。** 六个几何成功是 **{l8_success}**。
其原胞中位数为 14.5 原子、不等价位点为 5；仅有未收敛命中，不意味着这 6 个材料已经完成优化。与其余 38 个未匹配 formula 的定量特征差别见下一节。
六个成功 formula 的原胞原子数中位数为 **{l8_hit.primitive_atoms:.1f}**，未匹配组为 **{
        l8_miss.primitive_atoms:.1f}**；不等价位点中位数分别为 **{l8_hit.inequivalent_sites:.1f} / {
        l8_miss.inequivalent_sites:.1f}**。这使 L8 内部也存在可检验的规模差异，但仅 6 个成功样本不足以确立通用阈值。
这一规模区分并非每个等级都同样强：L1 成功/未匹配原胞中位数为 4/9，L3 为 5/14，L5 却同为 10，L8 为 9.5/16。L5 的同级差异仍需要具体组成和构型证据，不能用总体趋势替代。

### 2.2 输入预算相同，有效优化覆盖差别很大

所有 formula 都有 **1000 个生成候选**，不是 L1 获得了更多输入预算。生成模板统一含 `NFORM=1-4`，因此候选单胞可包含不同化学式单元数。
按实际候选单胞大小统计，收敛率由 1–4 原子的 88.668% 降至 17–32 原子的 1.306%，33 原子以上仅 7/20,391（0.034%）。

![候选单胞大小与优化覆盖](figures/formula_03_convergence.png)

这解释了**为什么高等级即使存在几何命中，最终收敛成功仍更少**；它不能独自解释全部几何未命中，因为未收敛终态也已纳入主判据。
事实上，L5 几何成功/未匹配组的候选收敛率中位数为 7.95%/20.25%，L8 为 5.15%/9.95%，在这两个等级内，几何成功组反而更低。这再次说明收敛率主要限制“能否交付收敛命中”，不能直接替代“是否经过参考等价几何”的解释。
剩余差异与较大原胞及更多不等价位点的构型搜索有关，但现有数据没有随机化生成策略或优化参数，不能把相关性写成已证实的单一因果机制。

## 3. 哪些结构特征最能区分成功和未匹配？

### 3.1 原胞规模是主要区分量；复杂度关联得到定量支持

按标准化 MP 原胞大小合并四个实际等级：

{
        table(
            primitive_total.reset_index().rename(
                columns={
                    "primitive_bin": "原胞原子数",
                    "total": "formula数",
                    "success": "几何成功",
                    "converged_success": "有收敛命中",
                    "success_pct": "几何成功率%",
                }
            )
        )
    }

![原胞大小与 formula 成功率](figures/formula_02_primitive_size.png)

以 formula 为单位对比全部成功与未匹配组：

{table(comparison_table[keys])}

Spearmanρ 的目标为成功=1、未匹配=0；“去等级均值后秩相关”先将特征转为全样本秩，再分别减去四个等级的组均值，对成功标签作相同去均值后计算相关，用于识别总体关联是否仅随等级变化。它不把 L1/L3/L5/L8 当作连续数值。
AUC 是本批数据中单特征区分未匹配的描述性概率，0.5 近似无区分力，接近 1 表示区分较强。
除对称操作数、收敛率采用“越低越易未匹配”的预设方向外，其余采用“越高越易未匹配”；未进行模型训练或独立测试，不能视为预测性能。
原胞原子数的ρ为 **{feature_index.loc["primitive_atoms", "rho_with_success"]:.3f}**、AUC 为 **{
        feature_index.loc["primitive_atoms", "failure_auc"]:.3f}**；已有复杂度分数的ρ为 **{
        feature_index.loc["complexity_score", "rho_with_success"]:.3f}**。
去除等级均值后，原胞原子数仍为 **{
        feature_index.loc["primitive_atoms", "within_level_rank_correlation"]:.3f}**，而不等价位点只有 **{
        feature_index.loc["inequivalent_sites", "within_level_rank_correlation"]:.3f}**、点群操作数为 **{
        feature_index.loc[
            "symmetry_operations", "within_level_rank_correlation"
        ]:.3f}**。因此，**原胞规模比“低对称”或位点数更能稳定区分本批同等级的成败**。
元素数的总体负相关在去等级均值后变为正相关，与 L3/L5 的多元成功反例一致；这不意味着添加元素能提高成功率。等级本就由这些特征组合划分，分层仍可能存在选择偏差和化学组成混杂。这些结果支持相关性，不是独立因果贡献。

原胞标准化采用 `symprec=0.01 Å, angle_tolerance=5°`；换成 `symprec=0.1 Å` 后，**{
        stable
    }/178** 个参考的原胞原子数保持不变，敏感记录完整保存在 `formula_features.csv`。
原胞 Niggli 基矢长度比只描述规范化晶格形状，不代表独立的构型自由度。空间群编号按类别处理，不计算编号大小的相关性。
终态体积指标先对每 formula 的全部可评价终态取 `|每原子体积/MP每原子体积 - 1|` 中位数，再比较 formula 组中位数；它是优化后的描述，不是事前预测因子。匹配允许体积缩放，因此体积偏差也不能直接等同于匹配失败。

### 3.2 化学组成与对称性：要结合原胞规模解读

各等级不同元素种类数的“成功/总数”：

{table(element_table.reset_index())}

同为多元结构，小原胞仍可能容易找回；同为二元和立方结构，Cr3Ga、Tb4Al 仍失败。L5 内部四元组成功 13/27，三元组仅 1/15，也不支持把元素数单独当作难度排序。因此不能用“多元更难”或“低对称更难”替代实际原胞和位点分析。
组成熵用原子分数的 `-Σx log2(x)` 定量描述，仅反映组成分布，不代表键合复杂性或模型对特定元素的准确度。
对空间群、晶系的逐等级成功/总数，以及不等价位点分层计数，见 `formula_categories.csv`；小类别样本量不足以作普遍结论。

### 3.3 候选多样性与弛豫：数量充足不代表覆盖目标构型

用 `(单胞原子数, 空间群, 不等价位点数)` 的类别数及 `exp(Shannon entropy)` 描述生成覆盖。上表显示不同等级的输入均有多种描述符类别；但这些代理不足以判定独立拓扑覆盖是否充分。
**这些是多样性代理，不能当成独立结构去重数量**：同一类别可有不同拓扑，同一等价结构也可能因数值畸变落到不同类别。现有证据不足以说“多样性越多一定越成功”。
生成阶段已有 27 个 formula 命中；弛豫终态达到 89 个，所有生成阶段成功的 formula 在终态仍有几何命中（未保留者：{
        ", ".join(geometric_lost) if geometric_lost else "无"
    }）。
逐候选仍可能失去初始命中；`formula_features.csv` 保留每任务的前后配对新增/丢失数。弛豫改善了总体找回，但不能保证每个候选沿参考方向演化。

能量只在**同一 formula、同一模型、已收敛集合**中解释：71 个有收敛命中的任务中，最低焓候选只命中 42 个，Top-10 命中 56 个。
这说明“已找到但最低焓排序没选中”是另一类问题。未收敛终态的焓不应当作平衡相能量；数据也不支持相对 MP 参考的同级别能量差。具体竞争构型与体积误差保留于候选附录。

## 4. 典型 formula：具体卡在哪里？

{table(cases_table)}

### 4.1 L1：逐个解释两个未匹配 formula，并纠正一个“旧失败”

{case_line("Cr3Ga")}
生成原子数 4/8/12/16 近均衡，但收敛者分别为 195/54/10/2，8 原子参考同尺寸候选仅 54 个收敛。最低焓收敛终态空间群 44、体积比 1.034，虽体积接近仍未匹配；宽松判据有 2 个收敛命中。
**有证据的判断**：存在近似构型及尺度选择偏差，失败并非巨大体积误差；不能仅凭这些数据确定是内部排列、优化路径还是模型偏差主导。

{case_line("Tb4Al")}
1000 个生成候选覆盖 5/10/15/20 原子，但收敛者只有 177 个 5 原子及 24 个 10 原子候选。最低焓收敛终态空间群 82、体积比 0.835；宽松判据有 12 个收敛命中。
**有证据的判断**：默认阈值下未复现参考，接近结构与显著体积偏差并存。参考属于高对称立方结构仍失败，说明空间群本身不是充分条件；需要进一步核对坐标/配位，不能把原因定为单一晶格收缩。

{case_line("ThB12")}
这是本次口径修订的重要例子：它在可解析未收敛终态中已经找回，故主表为成功；但 71 个收敛候选没有一个命中，旧报告才将其列为失败。**几何采样成功与优化成功是两个不同结果。**

### 4.2 L3/L5：小多元结构可以成功，大原胞与收敛瓶颈要分开看

{case_line("LiMgSnPt")}
四种元素仍能命中，原胞只有 4 原子。它与 Ge3N4 的对照说明元素种类数不是决定性排序。

{case_line("Ge3N4")}
二元但原胞 14 原子，更多原子必须形成正确的内部排列；仍有 201 个收敛候选，可排除“没有可用弛豫数据”作为原因。现有数据支持搜索未达到参考等价类，不能单独证明具体成键网络是原因。

{case_line("Au2ErSi2")}
原胞仅 5 原子但收敛集合未命中，未收敛终态已命中，表明小原胞也可能出现优化路径/收敛障碍；复杂度不是绝对成功保证。

{case_line("Li2NiO2")}
L5 中仍有较小的 5 原子原胞，且存在收敛命中，是该级可交付成功的代表。

{case_line("K2NaAlF6")}
与 Li2NiO2 相比，四元组成和较多原胞原子同时增加，但它已出现几何命中；应把改进重点放在命中候选的后续收敛复核，而不是将整个任务简单认定为未采样到。

### 4.3 L8：真实几何成功与未匹配的对照

{case_line("Ba3ZnN2O")}
{case_line("Ba2BiSbO6")}
二者属于 L8 中相对小的原胞（分别 7、10 原子），虽为多元材料仍有几何命中，但命中均未收敛。**可作为参考构型已进入搜索路径的证据，不能称为已完成的稳定结构预测。**

{case_line("Co3F6O6Sb4")}
MP 文件晶胞为 38 原子，标准原胞是 19 原子，不能把 38 当成原胞复杂度。仅 14 个候选收敛，全部为 19 原子，默认和宽松均未命中；其最低焓收敛终态体积比 0.952，与参考密度接近，却仍有不同内部结构。
**有证据的判断**：采样目标更大且有效优化覆盖极低，单纯放宽均匀体积容差不能解释或消除失败。

{case_line("RbLi3S2O9")}
参考本来就是 P1，最低焓收敛终态却为 SG35、体积比 1.428；只有 28 个 15 原子候选收敛。
**有证据的判断**：大内部构型空间、密度偏差与低收敛覆盖同时存在，不能归结为“预测对称性太低”。

上述候选代表、状态、体积比、MP ID 和结构路径见 `formula_cases.csv`；并非仅凭某一个代表结构推断整个 formula 的失败原因。

## 5. 最终结论：优先解决什么？

1. **直接答案是 43、26、14、6 个 formula 几何找回；有收敛命中的仅 42、24、5、0 个。** 两种结果必须同时保留，尤其不能把 L8 的未收敛命中当成优化完成。
2. **原胞原子数是本批最稳定的区分特征。** 总体相关 -0.738、去等级均值后仍为 -0.550；不等价位点和对称性的同级关联弱得多。L5 中成功/未匹配原胞中位数又同为 10，说明规模并非唯一决定因素。元素数和空间群单独不足以解释差异。
3. **高等级存在强烈的优化覆盖瓶颈。** 等额 1000 个输入并未转化为等额有效收敛结构，且 L5/L8 大量几何命中仍未收敛。应优先复核这些真实命中候选的优化状态、力与应力，而非直接盲目增加采样。
4. **未匹配与排序失败需采取不同改进。** 对 89 个未匹配 formula 检查目标原胞/化学式单元数、内部坐标与生成覆盖；对已有收敛命中但 Top-1 未命中的任务复核模型相对能量排序。
5. **原因边界要保留。** 现有数据是同一有限预算的观测结果，没有受控对照可分离采样、势能模型、优化器和阈值的因果贡献。建议按“小/大原胞 × 已几何命中/未命中”分组设计后续实验，不用等级标签代替机制分析。

## 附录：口径、详细清单与复现

- 默认匹配仍为已保存的 `StructureMatcher.fit`：`ltol=0.2, stol=0.3, angle_tol=5°`，允许原胞、晶胞基矢和整数超胞变换及体积归一化；保留元素身份，不作匿名匹配。空间群相同不是成功条件。
- 仅放宽 **收敛性筛选** 来落实本次任一弛豫终态的定义，没有重算或更改几何匹配阈值。全部有效终态含 `CONVERGED` 与 `NONCONVERGED`，`INVALID` 的缺失终态不产生匹配标签。
- [完整 formula 清单](formula_features.csv)、[四级主汇总](formula_summary.csv)、[定量特征比较](formula_feature_comparison.csv)、[原胞分组](formula_primitive_groups.csv)、[元素/位点/晶系分类](formula_categories.csv)、[典型案例](formula_cases.csv)、[数据核查](formula_audit.json)。
- [各等级成功/未匹配特征](formula_level_outcomes.csv) 保留分组样本量和中位数，可核对 L8 内部差别；L1 未匹配仅 2 例，不宜作统计外推。
- [候选与方法详细附录](appendix_candidate_analysis.md) 保留严格收敛口径的原统计、容差敏感性、能量排序与候选图。其 42/24/5/0 是收敛口径，请勿与本报告主成功数混用。
- 更新使用 `scripts/report_csp_analysis.py`（调用 `scripts/csp_formula_report.py`），复用 `shards/*.csv.gz`，只新增 178 个参考 CIF 的原胞特征计算和逐任务汇总；没有重跑 178,000 个候选匹配，也未修改实验数据。
- 复现：`MPLCONFIGDIR=/tmp/csp-mpl OPENBLAS_NUM_THREADS=1 /home/taokuijun/.Structure-search/bin/python scripts/report_csp_analysis.py`。
"""
    validation_path = destination / "formula_validation.json"
    if validation_path.exists():
        validation = json.loads(validation_path.read_text())
        body += (
            f"\n验证：相关测试 **{validation['unit_tests_passed']}** 项通过；"
            f"本次新增的 **{validation['nonconverged_only_formula_rechecks']}** 个仅未收敛终态命中 formula，"
            "各抽取一个真实终态，使用直接构造的 StructureMatcher 复核全部一致。"
            "汇总分母、主/收敛口径、数据异常及报告链接核对见 `formula_validation.json`。\n"
        )
    (destination / "report.md").write_text(body)


def build_formula_report(destination, inventory, data, table):
    audit = audit_sources(destination, inventory, data)
    features = build_formula_features(inventory, data)
    summary = formula_summary(features)
    features.to_csv(destination / "formula_features.csv", index=False)
    summary.to_csv(destination / "formula_summary.csv", index=False)
    comparisons, primitive_groups, level_features = quantitative_tables(features, destination)
    formula_figures(destination, summary, primitive_groups, data)
    cases = case_table(features, data, destination)
    audit.update(
        formula_total=len(features),
        geometric_success=int(features.outcome.eq("success").sum()),
        formula_data_unavailable=int(features.outcome.eq("data_unavailable").sum()),
        reference_primitive_size_sensitive=int(features.primitive_atoms.ne(features.primitive_atoms_symprec010).sum()),
    )
    (destination / "formula_audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n")
    write_formula_report(
        destination, features, summary, comparisons, primitive_groups, level_features, cases, audit, data, table
    )
    return summary
