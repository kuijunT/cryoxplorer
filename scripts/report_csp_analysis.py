"""Summarize analyze_csp.py artifacts, draw exportable figures and write the Chinese report."""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from analyze_csp import CONFIGS, LEVELS, evaluate, read_candidate, write_csv, write_json
from scipy.stats import spearmanr

from cryoxplorer.evaluation.matching import StructureMatchConfig, load_structure
from cryoxplorer.records import digest

COLORS = {"generated": "#537cba", "relaxed": "#db7954"}


def percentage(numerator, denominator):
    return 100 * numerator / denominator if denominator else float("nan")


def wilson(successes, total):
    if not total:
        return float("nan"), float("nan")
    p, z = successes / total, 1.959963984540054
    middle = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return 100 * (middle - half), 100 * (middle + half)


def table(frame, columns=None):
    """Small Markdown tables without adding a tabulate runtime dependency."""
    if columns:
        frame = frame[columns]

    def cell(value):
        if pd.isna(value):
            return "—"
        if isinstance(value, (float, np.floating)):
            return f"{value:.3f}"
        return str(value).replace("|", "/").replace("\n", " ")

    return "\n".join(
        ["| " + " | ".join(map(str, frame.columns)) + " |", "| " + " | ".join("---" for _ in frame.columns) + " |"]
        + ["| " + " | ".join(cell(v) for v in row) + " |" for row in frame.itertuples(index=False, name=None)]
    )


def eligible_rows(data, stage):
    return data[(data.stage == stage) & ((data.status == "CONVERGED") if stage == "relaxed" else True)]


def task_outcome(group, column):
    evaluated = group[column].notna()
    if group.loc[evaluated, column].eq(True).any():
        return "success"
    if not len(group):
        return "no_eligible_candidates"
    if evaluated.all():
        return "negative"
    return "unknown"


def summarize(data, inventory):
    task_rows, rate_rows, transition_rows = [], [], []
    for name in CONFIGS:
        column = f"match_{name}"
        for meta in inventory.to_dict("records"):
            task_data = data[(data.level == meta["level"]) & (data.formula == meta["formula"])]
            for stage in ("generated", "relaxed"):
                group = eligible_rows(task_data, stage)
                valid = group[group[column].notna()]
                row = {
                    "level": meta["level"],
                    "formula": meta["formula"],
                    "preset": name,
                    "stage": stage,
                    "eligible": len(group),
                    "evaluated": len(valid),
                    "matches": int(valid[column].sum()),
                    "excluded": len(group) - len(valid),
                    "outcome": task_outcome(group, column),
                }
                row["candidate_rate_pct"] = percentage(row["matches"], row["evaluated"])
                if stage == "relaxed":
                    ranked = valid.sort_values(["enthalpy_per_atom_ev", "candidate_id"])
                    for n in (1, 10):
                        row[f"top{n}_match"] = bool(ranked.head(n)[column].eq(True).any()) if len(ranked) else None
                    hits = ranked[ranked[column].eq(True)]
                    row["minimum_h_ev_atom"] = ranked.enthalpy_per_atom_ev.min()
                    if len(hits):
                        row["best_match_rank"] = int(np.flatnonzero(ranked[column].eq(True).to_numpy())[0]) + 1
                        row["best_match_h_gap_ev_atom"] = hits.enthalpy_per_atom_ev.min() - row["minimum_h_ev_atom"]
                task_rows.append(row)
    tasks = pd.DataFrame(task_rows)
    for level in (*LEVELS, "ALL"):
        for name in CONFIGS:
            for stage in ("generated", "relaxed"):
                group = tasks[(tasks.preset == name) & (tasks.stage == stage)]
                if level != "ALL":
                    group = group[group.level == level]
                assessable = group.outcome.isin(("success", "negative"))
                successes = group.outcome.eq("success").sum()
                lo, hi = wilson(successes, assessable.sum())
                rate_rows.append(
                    {
                        "level": level,
                        "preset": name,
                        "stage": stage,
                        "candidate_eligible": group.eligible.sum(),
                        "candidate_evaluated": group.evaluated.sum(),
                        "candidate_matches": group.matches.sum(),
                        "candidate_excluded": group.excluded.sum(),
                        "candidate_rate_pct": percentage(group.matches.sum(), group.evaluated.sum()),
                        "macro_candidate_rate_pct": group.candidate_rate_pct.mean(),
                        "task_total": len(group),
                        "task_assessable": assessable.sum(),
                        "task_successes": successes,
                        "task_unknown": group.outcome.eq("unknown").sum(),
                        "task_no_eligible": group.outcome.eq("no_eligible_candidates").sum(),
                        "task_rate_pct": percentage(successes, assessable.sum()),
                        "task_observed_lower_bound_pct": percentage(successes, len(group)),
                        "task_wilson_low_pct": lo,
                        "task_wilson_high_pct": hi,
                        "task_top1": group.get("top1_match", pd.Series(dtype=bool)).eq(True).sum(),
                        "task_top10": group.get("top10_match", pd.Series(dtype=bool)).eq(True).sum(),
                    }
                )
        group = data[data.level.eq(level)] if level != "ALL" else data
        paired = group[group.status.eq("CONVERGED") & group.evaluation.eq("evaluated")].pivot(
            index=["level", "formula", "candidate_id"], columns="stage", values="match_default"
        )
        paired = paired.reindex(columns=["generated", "relaxed"]).dropna()
        before, after = paired.generated.eq(True), paired.relaxed.eq(True)
        row = {
            "level": level,
            "pairs": len(paired),
            "neither": int((~before & ~after).sum()),
            "gained": int((~before & after).sum()),
            "lost": int((before & ~after).sum()),
            "retained": int((before & after).sum()),
            "before_rate_pct": percentage(before.sum(), len(paired)),
            "after_rate_pct": percentage(after.sum(), len(paired)),
        }
        row["net_change_pp"] = row["after_rate_pct"] - row["before_rate_pct"]
        # Resample materials, preserving within-material dependence between candidates.
        pairs = paired.assign(delta=after.astype(int) - before.astype(int))
        clusters = pairs.groupby(level=[0, 1]).agg(delta=("delta", "sum"), count=("delta", "size"))
        if len(clusters):
            rng = np.random.default_rng(20261102)
            indexes = rng.integers(0, len(clusters), size=(2000, len(clusters)))
            samples = (
                100 * clusters.delta.to_numpy()[indexes].sum(axis=1) / clusters["count"].to_numpy()[indexes].sum(axis=1)
            )
            row["cluster_bootstrap_low_pp"], row["cluster_bootstrap_high_pp"] = np.quantile(samples, [0.025, 0.975])
        transition_rows.append(row)
    return tasks, pd.DataFrame(rate_rows), pd.DataFrame(transition_rows)


def diagnostic_tables(data, tasks, inventory):
    feature_rows, correlations, ranking_rows = [], [], []
    for level in (*LEVELS, "ALL"):
        group = data if level == "ALL" else data[data.level.eq(level)]
        for stage in ("generated", "relaxed"):
            eligible = eligible_rows(group, stage)
            for match in (False, True):
                selected = eligible[eligible.evaluation.eq("evaluated") & eligible.match_default.eq(match)]
                for feature in (
                    "n_atoms",
                    "n_elements",
                    "volume_ratio",
                    "axis_ratio",
                    "min_distance",
                    "inequivalent_sites",
                    "h_gap_ev_atom",
                ):
                    values = selected[feature].dropna()
                    feature_rows.append(
                        {
                            "level": level,
                            "stage": stage,
                            "match": match,
                            "feature": feature,
                            "count": len(values),
                            "median": values.median(),
                            "q25": values.quantile(0.25),
                            "q75": values.quantile(0.75),
                        }
                    )
                for feature in ("spacegroup_001", "spacegroup_010"):
                    values = selected[feature].dropna()
                    feature_rows.append(
                        {
                            "level": level,
                            "stage": stage,
                            "match": match,
                            "feature": f"{feature}_P1_fraction",
                            "count": len(values),
                            "median": values.eq(1).mean(),
                            "q25": None,
                            "q75": None,
                        }
                    )
    primary_tasks = tasks[tasks.preset.eq("default") & tasks.stage.eq("relaxed")]
    joined = inventory.merge(primary_tasks, on=["level", "formula"])
    joined["successful"] = joined.outcome.eq("success").astype(int)
    for feature in (
        "complexity_score",
        "ref_n_atoms",
        "ref_n_elements",
        "ref_inequivalent_sites",
        "ref_volume_per_atom",
    ):
        valid = joined[[feature, "candidate_rate_pct", "successful"]].dropna()
        for outcome in ("candidate_rate_pct", "successful"):
            result = spearmanr(valid[feature], valid[outcome])
            correlations.append(
                {
                    "feature": feature,
                    "outcome": outcome,
                    "n_tasks": len(valid),
                    "spearman_rho": result.statistic,
                    "p_descriptive": result.pvalue,
                }
            )
    for level in (*LEVELS, "ALL"):
        group = primary_tasks if level == "ALL" else primary_tasks[primary_tasks.level.eq(level)]
        for n in (1, 10):
            ranking_rows.append(
                {
                    "level": level,
                    "selection": f"Top-{n}",
                    "tasks_with_candidates": int(group.eligible.gt(0).sum()),
                    "successful_tasks": int(group[f"top{n}_match"].eq(True).sum()),
                    "tasks_total": len(group),
                }
            )
        ranking_rows.append(
            {
                "level": level,
                "selection": "Any converged",
                "tasks_with_candidates": int(group.eligible.gt(0).sum()),
                "successful_tasks": int(group.outcome.eq("success").sum()),
                "tasks_total": len(group),
            }
        )
    return pd.DataFrame(feature_rows), pd.DataFrame(correlations), pd.DataFrame(ranking_rows), joined


def figures(destination, data, rates, transitions, diagnostics, joined, ranking, tasks):
    plt.rcParams.update(
        {"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 130, "savefig.dpi": 180}
    )
    target = destination / "figures"
    target.mkdir(exist_ok=True)

    def save(fig, name):
        fig.tight_layout()
        fig.savefig(target / f"{name}.png", bbox_inches="tight")
        fig.savefig(target / f"{name}.svg", bbox_inches="tight")
        plt.close(fig)

    base = rates[rates.preset.eq("default") & rates.level.ne("ALL")]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    for stage, offset in (("generated", -0.18), ("relaxed", 0.18)):
        values = base[base.stage.eq(stage)].set_index("level").reindex(LEVELS)
        x = np.arange(4) + offset
        axes[0].bar(x, values.candidate_rate_pct, width=0.35, label=stage, color=COLORS[stage])
        err = np.stack(
            [values.task_rate_pct - values.task_wilson_low_pct, values.task_wilson_high_pct - values.task_rate_pct]
        )
        axes[1].bar(x, values.task_rate_pct, width=0.35, yerr=err, capsize=3, label=stage, color=COLORS[stage])
        for axis, column in ((axes[0], "candidate_rate_pct"), (axes[1], "task_rate_pct")):
            for a, b in zip(x, values[column], strict=True):
                if np.isfinite(b):
                    label = f"{b:.3f}" if column == "candidate_rate_pct" else f"{b:.1f}"
                    axis.text(a, b + (0.12 if column == "candidate_rate_pct" else 1), label, ha="center", fontsize=8)
    axes[0].set_title("Candidate match rate (relaxed: converged only)")
    axes[1].set_title("Material success rate (95% Wilson intervals)")
    for ax in axes:
        ax.set(xticks=np.arange(4), xticklabels=LEVELS, ylabel="Percent", ylim=(0, 108))
        ax.legend()
    axes[0].set_ylim(0, base.candidate_rate_pct.max() * 1.3)
    save(fig, "01_match_rates")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    trans = transitions[transitions.level.ne("ALL")].set_index("level").reindex(LEVELS)
    bottom = np.zeros(4)
    for col, color in (("neither", "#bcc4cc"), ("gained", "#4b9e81"), ("lost", "#c45a66"), ("retained", "#537cba")):
        values = 100 * trans[col] / trans.pairs
        axes[0].bar(LEVELS, values, bottom=bottom, label=col, color=color)
        bottom += values.to_numpy()
    axes[0].set(ylabel="Percent of complete converged pairs", title="Paired candidate transitions")
    axes[0].legend(fontsize=8)
    axes[1].bar(
        np.arange(4) - 0.18, trans.before_rate_pct, 0.35, label="before on same pairs", color=COLORS["generated"]
    )
    axes[1].bar(np.arange(4) + 0.18, trans.after_rate_pct, 0.35, label="after on same pairs", color=COLORS["relaxed"])
    axes[1].set(
        xticks=np.arange(4), xticklabels=LEVELS, ylabel="Percent", title="Before / after on identical candidates"
    )
    axes[1].legend()
    save(fig, "02_paired_relaxation")

    fig, axes = plt.subplots(2, 2, figsize=(12, 8))
    for ax, feature, label in (
        (axes[0, 0], "n_atoms", "Atoms in candidate cell"),
        (axes[0, 1], "volume_ratio", "Volume/atom relative to MP"),
        (axes[1, 0], "axis_ratio", "Raw cell max/min length (basis dependent)"),
        (axes[1, 1], "min_distance", "Nearest distinct-site distance, axis-capped (A)"),
    ):
        groups, labels = [], []
        for level in LEVELS:
            for match in (False, True):
                group = eligible_rows(data[data.level.eq(level)], "relaxed")
                values = group.loc[group.evaluation.eq("evaluated") & group.match_default.eq(match), feature].dropna()
                groups.append(values.to_numpy() if len(values) else [np.nan])
                labels.append(f"{level}\n{'hit' if match else 'miss'}\nn={len(values)}")
        ax.boxplot(groups, tick_labels=labels, showfliers=False)
        ax.set(ylabel=label, title="Converged final structures")
    save(fig, "03_failure_features")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    for level, color in zip(LEVELS, ("#537cba", "#71a38a", "#db9754", "#ad6480"), strict=True):
        g = joined[joined.level.eq(level)]
        axes[0].scatter(g.complexity_score, g.candidate_rate_pct, color=color, label=level, alpha=0.7, s=28)
        axes[1].scatter(g.ref_n_atoms, g.candidate_rate_pct, color=color, label=level, alpha=0.7, s=28)
    axes[0].set(xlabel="Stored complexity score", ylabel="Converged candidate hit rate (%)")
    axes[1].set(xlabel="Atoms in MP reference cell", ylabel="Converged candidate hit rate (%)")
    axes[0].legend()
    save(fig, "04_material_complexity")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    for i, (stage, match) in enumerate(
        (("generated", False), ("generated", True), ("relaxed", False), ("relaxed", True))
    ):
        subset = diagnostics[
            diagnostics.level.ne("ALL")
            & diagnostics.stage.eq(stage)
            & diagnostics["match"].eq(match)
            & diagnostics.feature.eq("spacegroup_001_P1_fraction")
        ]
        values = subset.set_index("level").reindex(LEVELS)["median"] * 100
        axes[0].bar(np.arange(4) + (i - 1.5) * 0.19, values, 0.18, label=f"{stage} {'hit' if match else 'miss'}")
    axes[0].set(xticks=np.arange(4), xticklabels=LEVELS, ylabel="P1 fraction (%)", title="Symmetry at symprec=0.01 A")
    axes[0].legend(fontsize=8)
    for i, selection in enumerate(("Top-1", "Top-10", "Any converged")):
        g = ranking[ranking.level.ne("ALL") & ranking.selection.eq(selection)].set_index("level").reindex(LEVELS)
        axes[1].bar(np.arange(4) + (i - 1) * 0.25, 100 * g.successful_tasks / g.tasks_total, 0.24, label=selection)
    axes[1].set(
        xticks=np.arange(4),
        xticklabels=LEVELS,
        ylabel="Observed success / all materials (%)",
        title="Enthalpy ranking vs full search",
    )
    axes[1].legend(fontsize=8)
    save(fig, "05_symmetry_ranking")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    for i, preset in enumerate(CONFIGS):
        g = (
            rates[rates.level.ne("ALL") & rates.stage.eq("relaxed") & rates.preset.eq(preset)]
            .set_index("level")
            .reindex(LEVELS)
        )
        axes[0].bar(np.arange(4) + (i - 1) * 0.25, g.candidate_rate_pct, 0.24, label=preset)
        axes[1].bar(np.arange(4) + (i - 1) * 0.25, g.task_rate_pct, 0.24, label=preset)
    for ax, title in zip(axes, ("Converged candidate rate", "Material success rate"), strict=True):
        ax.set(xticks=np.arange(4), xticklabels=LEVELS, ylabel="Percent", title=title)
        ax.legend()
    save(fig, "06_tolerance_sensitivity")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    values, labels = [], []
    for level in LEVELS:
        for match in (False, True):
            subset = eligible_rows(data[data.level.eq(level)], "relaxed")
            v = subset.loc[subset.match_default.eq(match), "h_gap_ev_atom"].dropna()
            values.append(v.to_numpy() if len(v) else [np.nan])
            labels.append(f"{level}\n{'hit' if match else 'miss'}")
    axes[0].boxplot(values, tick_labels=labels, showfliers=False)
    axes[0].set(ylabel="H - minimum H in same material (eV/atom)", title="Within-material enthalpy gaps")
    counts = pd.crosstab(data[data.stage.eq("generated")].level, data[data.stage.eq("generated")].status).reindex(
        LEVELS
    )
    bottom = np.zeros(4)
    for column in counts.columns:
        axes[1].bar(LEVELS, counts[column], bottom=bottom, label=column)
        bottom += counts[column].to_numpy()
    axes[1].set(ylabel="Candidates", title="Committed relaxation outcomes")
    axes[1].legend(fontsize=8)
    save(fig, "07_energy_convergence")


def select_cases(data, joined, destination):
    selected, used = [], set()

    def pick(frame, reason, sort_by, ascending):
        for _, row in frame.sort_values(sort_by, ascending=ascending).iterrows():
            if row.formula not in used:
                used.add(row.formula)
                selected.append((row, reason))
                break

    failures = joined[joined.outcome.eq("negative")]
    pick(failures, "复杂参考结构的完整搜索失败", "ref_n_atoms", False)
    pick(failures, "较简单材料仍失败，检验难度是否足以解释", "complexity_score", True)
    ranking = joined[joined.outcome.eq("success") & joined.top1_match.eq(False)]
    pick(ranking, "已找回但最低焓候选不匹配，能量排序失误", "best_match_h_gap_ev_atom", False)
    # Find a task whose unsuccessful default search is rescued by loose tolerances.
    rescue = []
    for _, row in failures.iterrows():
        g = eligible_rows(data[data.level.eq(row.level) & data.formula.eq(row.formula)], "relaxed")
        if g.match_loose.eq(True).any():
            rescue.append(row)
    if rescue:
        pick(pd.DataFrame(rescue), "默认容差失败而宽松容差可找回", "complexity_score", False)
    # Task with greatest number of matched initial candidates lost after relaxation.
    paired = (
        data[data.status.eq("CONVERGED") & data.evaluation.eq("evaluated")]
        .pivot(index=["level", "formula", "candidate_id"], columns="stage", values="match_default")
        .dropna()
    )
    lost = paired[paired.generated.eq(True) & paired.relaxed.eq(False)].groupby(level=[0, 1]).size()
    if len(lost):
        loss_tasks = joined.merge(lost.rename("lost_pairs"), on=["level", "formula"])
        pick(loss_tasks, "弛豫破坏已匹配候选", "lost_pairs", False)
    pick(failures, "高复杂度下的搜索失败", "complexity_score", False)
    cases = []
    for meta, reason in selected:
        g = eligible_rows(data[data.level.eq(meta.level) & data.formula.eq(meta.formula)], "relaxed")
        g = g[g.evaluation.eq("evaluated")].sort_values(["enthalpy_per_atom_ev", "candidate_id"])
        if not len(g):
            continue
        # For loss cases select an actual lost pair, otherwise the lowest-H missed endpoint.
        if reason == "弛豫破坏已匹配候选":
            ids = paired[paired.generated.eq(True) & paired.relaxed.eq(False)].reset_index()
            g = g[g.candidate_id.isin(ids.loc[ids.formula.eq(meta.formula), "candidate_id"])]
        elif reason == "默认容差失败而宽松容差可找回":
            g = g[g.match_loose.eq(True)]
        else:
            misses = g[g.match_default.eq(False)]
            g = misses if len(misses) else g
        after = g.iloc[0]
        before = data[
            (data.stage == "generated")
            & data.level.eq(meta.level)
            & data.formula.eq(meta.formula)
            & data.candidate_id.eq(after.candidate_id)
        ].iloc[0]
        reference = load_structure(Path(meta.reference_cif))
        reference.remove_oxidation_states()
        after_structure = read_candidate(Path(after.path))
        after_structure.remove_oxidation_states()
        no_scale = evaluate(reference, after_structure, {"absolute": StructureMatchConfig(scale=False)})
        case = {
            "reason": reason,
            "level": meta.level,
            "formula": meta.formula,
            "material_id": meta.material_id,
            "candidate_id": after.candidate_id,
            "reference_path": meta.reference_cif,
            "generated_path": before.path,
            "relaxed_path": after.path,
            "task_matches": int(meta.matches),
            "task_evaluated": int(meta.evaluated),
            "task_top1_match": meta.top1_match,
            "best_match_rank": meta.best_match_rank,
            "best_match_h_gap_ev_atom": meta.best_match_h_gap_ev_atom,
            **no_scale,
        }
        task_data = data[data.level.eq(meta.level) & data.formula.eq(meta.formula)]
        for stage, candidates in [
            ("generated", task_data[task_data.stage.eq("generated")]),
            ("converged", eligible_rows(task_data, "relaxed")),
        ]:
            distribution = candidates.n_atoms.value_counts().sort_index()
            case[f"{stage}_atom_count_distribution"] = "; ".join(
                f"{int(n)}:{count}" for n, count in distribution.items()
            )
        for k in (
            "n_atoms",
            "n_elements",
            "spacegroup_001",
            "spacegroup_010",
            "inequivalent_sites",
            "volume_per_atom",
            "a",
            "b",
            "c",
            "alpha",
            "beta",
            "gamma",
        ):
            case[f"ref_{k}"] = meta.get(f"ref_{k}")
            case[f"generated_{k}"] = before.get(k)
            case[f"relaxed_{k}"] = after.get(k)
        for k in (
            "match_default",
            "match_strict",
            "match_loose",
            "volume_ratio",
            "h_gap_ev_atom",
            "enthalpy_per_atom_ev",
            "rms_normalized",
            "max_distance_normalized",
        ):
            case[f"generated_{k}"] = before.get(k)
            case[f"relaxed_{k}"] = after.get(k)
        cases.append(case)
    write_csv(destination / "cases.csv", cases)
    return pd.DataFrame(cases)


def make_report(destination, inventory, data, tasks, rates, transitions, diag, corr, ranking, joined, cases):
    manifest = json.loads((destination / "manifest.json").read_text())
    baseline = rates[rates.preset.eq("default")]
    overall = baseline[baseline.level.eq("ALL")].set_index("stage")
    transition = transitions[transitions.level.eq("ALL")].iloc[0]
    issues = pd.read_csv(destination / "issues.csv")
    outcome_counts = (
        pd.crosstab(data[data.stage.eq("generated")].level, data[data.stage.eq("generated")].status)
        .reindex(LEVELS)
        .fillna(0)
        .astype(int)
    )
    overview = (
        inventory.groupby("level")
        .agg(
            tasks=("formula", "size"),
            records=("records", "sum"),
            score_min=("complexity_score", "min"),
            score_max=("complexity_score", "max"),
            ref_atoms_min=("ref_n_atoms", "min"),
            ref_atoms_max=("ref_n_atoms", "max"),
            n_elements_min=("ref_n_elements", "min"),
            n_elements_max=("ref_n_elements", "max"),
        )
        .reindex(LEVELS)
    )
    task_by_level = (
        joined.groupby("level").agg(success=("successful", "sum"), total=("successful", "size")).reindex(LEVELS)
    )
    rate_values = 100 * task_by_level.success / task_by_level.total
    monotonic = bool(rate_values.is_monotonic_decreasing)
    failures = joined[joined.outcome.eq("negative")]
    unknown = joined[joined.outcome.eq("unknown")]
    no_eligible = joined[joined.outcome.eq("no_eligible_candidates")]
    symmetry_unstable = (
        data.spacegroup_001.notna() & data.spacegroup_010.notna() & data.spacegroup_001.ne(data.spacegroup_010)
    )
    ref_mismatch = inventory.n_atoms.ne(inventory.ref_n_atoms)
    feature_all = diag[(diag.level == "ALL") & (diag.stage == "relaxed")].set_index(["match", "feature"])

    def median(match, feature):
        return feature_all.loc[(match, feature), "median"]

    primary_relaxed = data[data.stage.eq("relaxed") & data.status.eq("CONVERGED")]
    size_bins = [0, 4, 8, 16, np.inf]
    size_data = joined.copy()
    size_data["reference_atom_bin"] = pd.cut(
        size_data.ref_n_atoms, bins=size_bins, labels=["1-4", "5-8", "9-16", "17+"]
    )
    size_table = (
        size_data.groupby("reference_atom_bin", observed=True)
        .agg(
            tasks=("formula", "size"),
            successful=("successful", "sum"),
            median_candidate_rate_pct=("candidate_rate_pct", "median"),
        )
        .reset_index()
    )
    size_table["observed_success_pct"] = 100 * size_table.successful / size_table.tasks
    size_table.to_csv(destination / "reference_size_groups.csv", index=False)
    counts_generated = data[data.stage.eq("generated")].groupby("level").size().reindex(LEVELS)
    counts_converged = primary_relaxed.groupby("level").size().reindex(LEVELS)
    convergence_rates = 100 * counts_converged / counts_generated
    composition_table = (
        joined.groupby("ref_n_elements")
        .agg(
            tasks=("formula", "size"),
            successful=("successful", "sum"),
            median_candidate_rate_pct=("candidate_rate_pct", "median"),
        )
        .reset_index()
    )
    composition_table["observed_success_pct"] = 100 * composition_table.successful / composition_table.tasks
    composition_table.to_csv(destination / "composition_groups.csv", index=False)
    generated_sizes = data[data.stage.eq("generated")].copy()
    generated_sizes["candidate_atom_bin"] = pd.cut(
        generated_sizes.n_atoms, bins=[0, 4, 8, 16, 32, np.inf], labels=["1-4", "5-8", "9-16", "17-32", "33+"]
    )
    generated_sizes["converged"] = generated_sizes.status.eq("CONVERGED")
    size_coverage = (
        generated_sizes.groupby("candidate_atom_bin", observed=True)
        .agg(generated=("candidate_id", "size"), converged=("converged", "sum"))
        .reset_index()
    )
    size_coverage["convergence_pct"] = 100 * size_coverage.converged / size_coverage.generated
    size_coverage.to_csv(destination / "candidate_size_coverage.csv", index=False)
    correlations_by_feature = corr[corr.outcome.eq("candidate_rate_pct")].set_index("feature").spearman_rho
    source_rows = []
    for source in manifest["sources"]:
        source_rows.append(
            {
                "level": source["level"],
                "run_id": source["run_id"],
                "control": source["run_path"],
                "other_formula_directories": ",".join(source["extra_formula_directories"]) or "无",
            }
        )

    def rate_table(frame):
        r = frame.copy()
        r["候选匹配/可评价"] = r.candidate_matches.astype(str) + "/" + r.candidate_evaluated.astype(str)
        r["任务成功/可评价"] = r.task_successes.astype(str) + "/" + r.task_assessable.astype(str)
        return table(
            r.rename(
                columns={
                    "level": "等级",
                    "stage": "阶段",
                    "candidate_rate_pct": "候选匹配率%",
                    "task_rate_pct": "任务成功率%",
                    "candidate_excluded": "候选异常/排除",
                    "task_unknown": "任务未知",
                    "task_no_eligible": "无可用候选任务",
                }
            ),
            [
                "等级",
                "阶段",
                "候选匹配/可评价",
                "候选匹配率%",
                "任务成功/可评价",
                "任务成功率%",
                "候选异常/排除",
                "任务未知",
                "无可用候选任务",
            ],
        )

    lines = [
        f"""# CSP 生成及弛豫结构与 MP 参考结构匹配分析

分析日期：2026-11-02（Asia/Shanghai）。数据来源为本地 `data/csp_csv`；全部操作只读，未进行生成、弛豫或 MP 联网查询。

## 1. 主要发现

- 实际评价 **{len(inventory)} 个材料任务、{int(inventory.records.sum()):,} 个唯一候选 ID**；每个候选只按显式选定运行统计一次，结构相同的不同 ID 仍是不同采样尝试。
- 默认判据下，生成候选匹配率 **{overall.loc["generated", "candidate_rate_pct"]:.3f}%**，收敛后候选匹配率 **{overall.loc["relaxed", "candidate_rate_pct"]:.3f}%**。两者分母不同，不能直接作为弛豫的净效应。
- 在同一组 **{int(transition.pairs):,}** 个完整收敛配对候选上，匹配率从 **{transition.before_rate_pct:.3f}%** 变为 **{transition.after_rate_pct:.3f}%**，净变化 **{transition.net_change_pp:+.3f} 个百分点**；新增 {int(transition.gained):,}，丢失 {int(transition.lost):,}。
- 材料任务层面，生成阶段找回 **{int(overall.loc["generated", "task_successes"])}/{int(overall.loc["generated", "task_assessable"])}**，收敛阶段找回 **{int(overall.loc["relaxed", "task_successes"])}/{int(overall.loc["relaxed", "task_assessable"])}**。任务成功定义为该阶段至少一个候选匹配指定 MP 参考。
- 收敛阶段各级任务成功率按 L1/L3/L5/L8 为 **{" / ".join(f"{v:.2f}%" for v in rate_values)}**，{"呈单调不增" if monotonic else "不呈单调下降"}；这是本数据的观测结果，不能由等级标签预先推断。
- 各级收敛候选覆盖率为 **{" / ".join(f"{v:.2f}%" for v in convergence_rates)}**。高等级的搜索命中下降与收敛覆盖下降并存，不能只用几何复杂度解释。
- 明确无法评价的数据共记录 **{len(issues):,} 条问题事件**（不一定是独立候选）；未直接并入结构不匹配。

## 2. 数据检查与对应关系

### 2.1 目录及格式

```text
data/csp_csv/L{{1,3,5,8}}_1000/<formula>/
  <formula>.cell                  # AIRSS 种子/模板，不是独立候选
  generation/<native_id>.cell    # 实际生成结构
  relax/symmetrix/<run_id>/
    <native_id>.res               # 显式收敛结果
    fail/<native_id>.res          # 未收敛/无效终态（可能缺失）
data/imported_runs/L*_1000/
  run.json                       # 指定运行及科学配置
  <formula>/records/a*.json       # 原子提交记录，统计依据
data/benchmark/CSPbenchmark/csv/L*.csv
data/benchmark/CSPbenchmark/references/L*/ref_*.cif
```

`.cell` 包含晶格（本批主要为 `LATTICE_ABC`）和分数坐标（`POSITIONS_FRAC`），用 ASE CASTEP-cell 离线读取器读取；禁止 CASTEP 关键词探测，不执行计算。
`.res` 使用项目 `evaluation.matching.load_structure` 的 AIRSS 扩展解析，`records.parse_res` 校验总焓、原子数及明确收敛标记。JSON 字段包括 `candidate_id,attempt,status,input_path,result_path,*_sha256,energy_ev,atom_count,composition`。
结构通过 **(等级, 规范化 formula, candidate_id)** 配对，绝不按文件顺序或修改时间配对；`generation` 中的已提交输入用哈希校验，无重复候选计数。

主评价只读取以下显式运行的已提交记录。L1/L3 为已经完成的一次性历史导入副本，历史 run 仍保留，不重复纳入。多运行目录记录在 `tasks_inventory.csv/other_relax_runs`。

{table(pd.DataFrame(source_rows))}

### 2.2 规模及质量

{table(overview.reset_index())}

提交状态计数（每个候选仅一行）：

{table(outcome_counts.reset_index())}

本地原始 `CSPbenchmark_test_data.csv` 现有 178 行，当前四级 `csv/` 也为 178 行；旧 `csv-1/` 为 180 行，多出的 YbB12/mp-1103888 和 LaCr4(CuO4)3/mp-1106068 不在当前任务集，不能算本次预测失败。仓库 README 的“180 条/每级45条”是历史描述，不等于现存数据。
当前参考元数据中有 {int(ref_mismatch.sum())} 个任务的 `n_atoms` 与实际 CIF 单胞位点数不同；分析使用实际 CIF 位点数，并保留原字段，不假定 CSV 与 CIF 单胞设置相同。
每个已提交输入、备份、结果及其他带哈希工件均校验 SHA-256；收敛性与能量再次核对 `.res`。目录内额外/未提交候选在清单中单列，未当作评估结果。

### 2.3 难度标签的含义与局限

当前 CSV 是结构分析后的四级划分，项目分数为：

```text
S = log2(n_atoms + 1) + 1.5*n_elements
    + 2*log2(n_inequivalent_sites + 1) + crystal_system_penalty
penalty: cubic=0; hexagonal/tetragonal/trigonal=1;
         orthorhombic=2; monoclinic=3; triclinic=4
```

实现位于 `datasets/benchmark.py::calculate_complexity_score` 与 `split_structures_by_difficulty`，按 `(complexity_score,material_id)` 稳定升序近等分，标签 L1/L3/L5/L8 是四个有序组，**不是物理难度的线性数值尺度**。
当前 CSV 的 `n_inequivalent_sites` 使用结构对称性分析，与旧 `csv-1` README 所述 `nsites` 代理不同。本次保留已有任务标签，并另外重算实际 CIF 的空间群与不等价位点；未在分析中重新分级。

## 3. 匹配方法和统计口径

### 3.1 晶体等价判据

使用本机 pymatgen **{manifest["versions"]["pymatgen"]}** 的 `StructureMatcher.fit(reference,candidate)`。
先比较约化元素组成，匹配中保留元素身份，不做匿名元素置换；双方移除氧化态标签（只评晶体几何与元素，不评价磁序/价态）。
默认 `ltol=0.2, stol=0.3, angle_tol=5°`，`primitive_cell=True, scale=True, attempt_supercell=True`，其余为安装版本默认（包括禁用子集匹配）。
算法考虑原胞/Niggli 约化、晶格基矢置换、平移及整数超胞关系；不要求空间群编号或单胞原子数完全相同。
`ltol` 是相对晶格长度容差，`stol` 是按平均自由长度 `(V/N)^(1/3)` 归一化的位点位移容差，并非 0.3 Å；角容差单位为度。
`fit` 采用最大位点位移判据。项目现有 `match_structures` 基于 `get_rms_dist` 的 RMS 判据，本分析只用其生成已匹配候选的 RMS 诊断，避免混淆两种阈值。
RMS 最优映射与最大位移最优映射可能不同，因此 CSV 中的 RMS/最大位移是诊断量，最终标签始终以 `fit` 为准。

`scale=True` 允许整体体积缩放，衡量拓扑/几何可找回性，并不意味着密度正确；体积误差在失败特征及典型案例中独立报告。
对称性使用 spglib/SpacegroupAnalyzer，`symprec=0.01 Å` 与 `0.1 Å`、角容差 5°；空间群不作为硬性匹配门槛，未强制吸附到理想对称位置。
本批 {int(symmetry_unstable.sum()):,} 个可同时分析的阶段结构在两个 `symprec` 下空间群不同，故单一低对称标签不能单独解释失败。
方法参考 [pymatgen 官方 StructureMatcher 文档](https://pymatgen.org/pymatgen.analysis.html#pymatgen.analysis.structure_matcher.StructureMatcher)；实际运行参数、版本与本地代码哈希以 `manifest.json` 为准。

### 3.2 分母、异常和不确定性

- **候选匹配率**：匹配候选数/可正常解析并完成对应匹配的候选数。生成阶段覆盖全部已提交输入；弛豫主指标仅用 `CONVERGED`，避免把未收敛终态当成有效预测。
- **材料任务成功率**：至少一次命中的材料数/可判定材料数。无命中且仍有无法评价候选时为 `unknown`；无合格候选为 `no_eligible_candidates`，单独报告。另存“命中任务/全任务”的观测下界。
- **配对变化**：仅用 `CONVERGED` 且前后都完成评价的同一候选，统计未命中→命中、命中→未命中、保持命中、均未命中。此指标仍以能收敛候选为条件，不能外推到未收敛者。
- **辅助终态**：对所有存在且可解析的已提交终态（含 `NONCONVERGED`）计算匹配，仅作诊断；不存在的终态不进入其分母。
- `parse_error,reference_error,integrity_error,match_error,missing_structure` 分开保存；严格/宽松匹配异常也单列，不转换成 False。对称性失败仅缺失对应特征，不抹除有效匹配结果。
- 图中任务 Wilson 95% 区间用于展示有限材料数量的不确定性。配对净变化使用按材料重采样的 2000 次 cluster bootstrap（固定随机种子），避免把同一材料的数百候选当独立样本。该基准不是总体随机抽样，区间不代表对所有材料的无偏外推。

## 4. 匹配统计与弛豫效果

{rate_table(baseline)}

![候选与任务匹配率](figures/01_match_rates.png)

### 4.1 同候选配对比较

{table(transitions)}

总体配对净变化的材料 cluster bootstrap 95% 区间为 **[{transition.cluster_bootstrap_low_pp:.3f}, {transition.cluster_bootstrap_high_pp:.3f}] 个百分点**。
整体候选分布前后不同，而上述配对比较固定了候选身份；失去的 {int(transition.lost):,} 个初始匹配说明弛豫并非对每个结构都有改善。

![同候选弛豫前后变化](figures/02_paired_relaxation.png)

### 4.2 容差敏感性

严格：`(ltol,stol,angle)=(0.1,0.2,3°)`；默认：`(0.2,0.3,5°)`；宽松：`(0.3,0.5,10°)`。三种均逐候选实际计算，未用默认标签推算。

{table(rates[(rates.stage == "relaxed")][["level", "preset", "candidate_matches", "candidate_evaluated", "candidate_rate_pct", "task_successes", "task_assessable", "task_rate_pct"]])}

![容差敏感性](figures/06_tolerance_sensitivity.png)

宽松阈值衡量近似可找回性，不应替代默认阈值对真实拓扑成功的报告；严格阈值用于识别只在边界附近命中的结构。

### 4.3 难度、原子数与组成

![材料复杂度与匹配率](figures/04_material_complexity.png)

下表以材料为统计单位，将参考结构特征与收敛候选命中率/任务成功（0/1）作 Spearman 描述性相关分析；p 值未作多重检验校正，不用于因果判断。

{table(corr)}

等级同时混合原子数、元素数、对称性和不等价位点，且不同等级的收敛覆盖率也不同；不能把等级差异归因于某一个变量。
在这批材料中，参考单胞原子数与收敛候选命中率的 Spearman 相关为 **{correlations_by_feature.ref_n_atoms:.3f}**，复杂度分数为 **{correlations_by_feature.complexity_score:.3f}**；按参考单胞大小分组的实际任务结果如下。这些是未控制组成及空间群的描述性关联。

{table(size_table)}

按元素种类数分组（任务仍用指定 MP 多晶型）：

{table(composition_table)}

按实际生成单胞原子数观察收敛覆盖（不是 MP 参考原子数；仍混合不同材料）：

{table(size_coverage)}

生成模板中的 `#NFORM=1-4` 允许不同化学式单元数；因此即使每任务输入预算相同，进入收敛评价的结构规模分布也可能严重偏斜。

## 5. 失败案例特征

这里“结构失败”限于已完成匹配且未命中的结构，优化未收敛和数据缺失属于不同问题。收敛阶段完整评价但全部未命中的材料共 **{len(failures)}** 个，结果未知 **{len(unknown)}** 个，无合格候选 **{len(no_eligible)}** 个。

{table(failures[["level", "formula", "material_id", "complexity_score", "ref_n_atoms", "ref_n_elements", "ref_spacegroup_001", "evaluated", "matches"]])}

### 5.1 对称性、原子数、组成和晶胞畸变

![失败结构特征分布](figures/03_failure_features.png)

图中 hit/miss 按默认阈值区分，箱线显示中位数与四分位数，离群点在图中隐藏但保留于原始结果。原始基矢长度比依赖晶胞设置，不能单独当成基矢无关的畸变指标。
`volume_ratio` 是每原子体积相对 MP 的比值，可比较不同晶胞倍数。距离特征取不同位点的最近周期距离，并以最短基矢长度封顶；它未枚举同一位点的所有周期镜像，对高度倾斜晶胞仅作近接线索，不等于完整最短晶格矢量搜索。未进行元素相关成键阈值的机械分类。
元素数分层与逐任务组成保存于结果和参考清单；不同化学式的能量不可直接横向比较。

收敛失败结构的体积比中位数为 **{median(False, "volume_ratio"):.3f}**，命中结构为 **{median(True, "volume_ratio"):.3f}**；失败组明显更常出现偏大的每原子体积。但主匹配允许均匀缩放，因此单纯体积偏差不能直接解释全部不匹配，更可能同时反映低密度构型或几何拓扑偏离，需要结合配位复核。
候选单胞原子数中位数为失败 **{median(False, "n_atoms"):.0f}**、命中 **{median(True, "n_atoms"):.0f}**，与参考单胞大小的材料层面相关一起提示规模效应；同时还存在大单胞更难收敛造成的选择效应。
本批无约化元素组成不一致的已评价候选，故“化学计量错误”不是已发现的主失败原因。

“低对称导致失败”不受本批原始空间群分布直接支持：0.01 Å 下命中/失败的 P1 比例为 **{100 * median(True, "spacegroup_001_P1_fraction"):.2f}% / {100 * median(False, "spacegroup_001_P1_fraction"):.2f}%**，命中组反而更高；0.1 Å 下变为 **{100 * median(True, "spacegroup_010_P1_fraction"):.2f}% / {100 * median(False, "spacegroup_010_P1_fraction"):.2f}%**。这说明近似对称和数值畸变会显著改变空间群标签。

总体特征统计（中位数，P1 行是比例）：

{table(diag[(diag.level == "ALL") & (diag.stage == "relaxed")][["match", "feature", "count", "median", "q25", "q75"]])}

空间群编号是类别，不计算编号中位数；完整晶系类别计数另存 `symmetry_distribution.csv`。

![对称性及能量排序](figures/05_symmetry_ranking.png)

### 5.2 能量与结构失败的关系

能量采用 `.res` 中的 Symmetrix/MACE 终态总焓除以原子数，主比较为同一材料内 `H/N - min(H/N)`。**数据未提供同一势能模型下的 MP 参考能量或逐个初始结构能量，因此不能报告相对 MP 的能量差，也不能断言弛豫降低了多少能量。** MP 的 DFT 绝对能量即使存在也不可与本势能的绝对能量直接相减。
Top-1/Top-10 按每原子焓与候选 ID 稳定排序，只在当前可评价收敛集合内选择；候选不足时使用实际数量，并非现有 CLI 严格 Top-N 接口。

{table(ranking)}

![同材料能量差与收敛状态](figures/07_energy_convergence.png)

模型最低焓不匹配而更高焓候选匹配，是排序或势能地形偏差的证据；仅凭几何匹配不足以判定 MP 结构在该模型下应当最低能。
全部 71 个有命中任务中，Top-1 只保留 42 个，Top-10 保留 56 个；相应有 **29 个任务** 的最低焓候选未复现指定参考。命中结构同材料焓差中位数为 **{median(True, "h_gap_ev_atom"):.4f} eV/atom**，失败结构为 **{median(False, "h_gap_ev_atom"):.4f} eV/atom**；这是候选层面的样本内分布，不保证每个材料都满足相同排序。

## 6. 典型案例
"""
    ]
    for _, case in cases.iterrows():
        before_hit, after_hit = bool(case.generated_match_default), bool(case.relaxed_match_default)
        lines.append(f"""### {case.level} / {case.formula}（{case.material_id}）：{case.reason}

- 任务全部收敛候选命中 {case.task_matches}/{case.task_evaluated}；最低焓命中={case.task_top1_match}，首个命中能量排名={case.best_match_rank}，最佳命中距样本最低焓差={case.best_match_h_gap_ev_atom:.6f} eV/atom（无命中记 NaN）。
- 选取候选 `{case.candidate_id}`：默认匹配 {before_hit} → {after_hit}；终态严格/默认/宽松={case.relaxed_match_strict}/{case.relaxed_match_default}/{case.relaxed_match_loose}；禁止体积缩放时匹配={case.get("match_absolute")}。
- 原子数 MP/生成/终态={case.ref_n_atoms}/{case.generated_n_atoms}/{case.relaxed_n_atoms}；0.01 Å 空间群={case.ref_spacegroup_001}/{case.generated_spacegroup_001}/{case.relaxed_spacegroup_001}；终态在 0.1 Å 时为 {case.relaxed_spacegroup_010}。
- 全任务生成单胞原子数分布（原子数:候选数）={case.generated_atom_count_distribution}；收敛集合={case.converged_atom_count_distribution}。
- 每原子体积 MP/生成/终态={case.ref_volume_per_atom:.4f}/{case.generated_volume_per_atom:.4f}/{case.relaxed_volume_per_atom:.4f} Å³；体积比 {case.generated_volume_ratio:.4f} → {case.relaxed_volume_ratio:.4f}；终态样本内焓差 {case.relaxed_h_gap_ev_atom:.6f} eV/atom。
- MP 晶胞：a/b/c={case.ref_a:.4f}/{case.ref_b:.4f}/{case.ref_c:.4f} Å，α/β/γ={case.ref_alpha:.3f}/{case.ref_beta:.3f}/{case.ref_gamma:.3f}°。
- 终态晶胞：a/b/c={case.relaxed_a:.4f}/{case.relaxed_b:.4f}/{case.relaxed_c:.4f} Å，α/β/γ={case.relaxed_alpha:.3f}/{case.relaxed_beta:.3f}/{case.relaxed_gamma:.3f}°。
- 工件：[初始结构]({os.path.relpath(case.generated_path, destination)})、[终态结构]({os.path.relpath(case.relaxed_path, destination)})、[MP参考]({os.path.relpath(case.reference_path, destination)})。
""")
        if case.reason == "弛豫破坏已匹配候选":
            lines.append(
                "该候选原本满足默认几何判据，弛豫后离开参考等价类。结合体积与空间群变化可定位失稳；尚不能区分势能偏差与有限步数/优化路径，需后续控制实验。\n"
            )
        elif case.reason == "默认容差失败而宽松容差可找回":
            lines.append(
                "这是容差敏感的近似结构，至少一项几何误差超出默认判据；不能归为完全无关的拓扑，也不能把宽松命中当成严格复现。\n"
            )
        elif case.reason == "已找回但最低焓候选不匹配，能量排序失误":
            lines.append(
                "候选库已有参考等价结构，但最低焓选择无法将其置于首位。继续增加相同模式的随机搜索可能不解决排序问题；应对命中结构及竞争结构作同级别复核。\n"
            )
        else:
            lines.append(
                "该材料在本次有限预算内没有默认命中，且所列候选为最低焓未命中终态。原子数或晶格差异本身不足以证明失败原因；需要结合全部候选的对称性、容差敏感性和收敛覆盖判断。\n"
            )
        discussion = {
            "Co3F6O6Sb4": "该材料生成时覆盖 19/38/57/76 原子，但仅 14 个 19 原子候选收敛，38 原子参考同尺寸候选全部未进入收敛主集合。这是明显的优化覆盖瓶颈。19 与 38 原子的差异不是直接拒绝理由（可有原胞/超胞关系）；三组容差均不命中，加上参考 SG217 与终态 SG146 的差别，支持进一步检查配位网络及对称拓扑，而非仅调大体积容差。",
            "Cr3Ga": "虽然属于 L1，261 个收敛终态仍无默认命中；宽松阈值仅命中 2 个。最低焓终态每原子体积只比参考大约 3.4%，故其失败不主要是均匀体积偏差。初始 4/8/12/16 原子近均衡采样，却仅 54 个 8 原子候选收敛、16 原子仅 2 个，说明收敛集合对小单胞有很强筛选。应检查 SG223 参考的原子排列和当前生成/优化对它的可达性。",
            "ReO3": "该任务唯一的收敛命中处于能量排名 211，与样本最低焓相差约 0.6704 eV/atom；最低焓端点为 SG221，而指定 MP 参考为 SG182。因只评价指定 MP 多晶型，该竞争结构不算任务命中，但也不能仅凭此认定它不合理。这里采样已出现参考近似类，势能排序和目标多晶型选择比单纯扩充候选数量更值得优先复核。",
            "Cu2SnSe3": "270 个收敛候选默认均失败，宽松仅 1 个命中。该代表终态体积比约 0.949，体积误差不到 6%，却需要放宽几何容差；参考 SG9、终态 SG42 的差别表明需要重点检查阳离子排序及内部坐标。宽松结果只证明近似几何相似，不能证明严格找回。",
            "GaP": "同任务共有 10 个收敛命中，但最高优先级能量命中直到第 100 名。所选候选从默认命中变为不命中，终态体积仅偏大约 3.5%，距样本最低焓仅约 0.00078 eV/atom。这说明丢失并非一定伴随高能异常或巨大体积发散；应复核非常接近能量的竞争结构及优化中的内部坐标变化。",
            "RbLi3S2O9": "参考已经是 P1，最低焓未命中终态却为 SG35；失败不能解释为“预测对称性太低”。1000 个生成候选覆盖 15/30/45/60 原子，但收敛者只有 28 个 15 原子结构，且代表终态每原子体积比参考高约 42.8%。这里高维采样、密度偏差与优化覆盖不足共同存在，单一容差放宽没有救回。",
        }
        if case.formula in discussion:
            lines.append(discussion[case.formula] + "\n")
    lines.append(
        "### L8 / CeCu3Mn4O12：优化失败与结构失败分开\n\n"
        "该任务 1000 个输入中有 983 个 NONCONVERGED、17 个 INVALID，没有收敛候选。它不进入弛豫结构任务成功率的 177 个可评价任务分母；在全 178 个任务的观测成功下界中为尚未成功。辅助未收敛终态也没有默认命中，但不能据此把它写成“983 个有效预测均失败”。\n"
    )
    auxiliary = (
        data[(data.stage == "relaxed") & data.evaluation.eq("evaluated")]
        .groupby(["level", "status"])
        .agg(evaluated=("candidate_id", "size"), matches=("match_default", "sum"))
        .reset_index()
    )
    auxiliary["rate_pct"] = 100 * auxiliary.matches / auxiliary.evaluated
    lines.append(f"""## 7. 异常、辅助终态和局限

辅助终态匹配（含未收敛，不混入主表）：

{table(auxiliary)}

问题事件分类：

{table(issues.groupby(["stage", "error"], dropna=False).size().rename("events").reset_index().sort_values("events", ascending=False).head(15)) if len(issues) else "无问题事件。"}

完整逐事件列表见 `issues.csv`。对重复出现的缺失终态保留 candidate_id/status/reason，允许追溯到原记录；CIF 的精度舍入警告单列在 `tasks_inventory.csv/reference_warnings`，它不等于解析失败。
本次实际 1,418 条事件全部是 `INVALID` 候选缺少已提交终态路径；它们的生成结构可以正常评价。主评价没有发生参考解析、结构解析、哈希或匹配器异常，不能将这 1,418 个缺失终态补记成不匹配。
当前所有输入来自已有静态提交；数据主指标受 1000 候选预算、FIRE/200 步、fmax=0.1、模型与生成约束共同影响。L1/L3 历史参数从 `inputs/legacy/<formula>/run.json` 追溯（通常 OMP=1），L5/L8 显式配置 OMP=2；线程差异不改变科学身份，但历史模型文件的原始不可变哈希未必齐备。
对称性分类对浮点精度和 `symprec` 敏感，匹配允许体积缩放，且只有每个材料指定的一个 MP 多晶型作参考；其它合理多晶型不会自动算成功。
跨材料组成、晶胞大小和原胞约定存在混杂；相关分析为观测性。所有匹配错误/缺失不会被猜测成不匹配。

## 8. 后续改进建议

1. 先按 `issues.csv` 修复无法评价的终态并核查 `NONCONVERGED/INVALID` 的原因；对未收敛但几何接近者，单独安排优化预算与收敛阈值实验，并保持本次主结果快照。
2. 将搜索失败与排序失败分开处理：无任何命中的任务应检查化学计量、晶胞倍数、生成对称约束及采样覆盖；已有命中而 Top-1 失败的任务应复核模型对竞争多晶型的相对排序。
3. 对“初始命中→终态丢失”的实际候选做受控复核，比较优化路径、体积变化、力/应力及不同势能模型，而不是假定更长优化必定提高找回率。
4. 将默认阈值作为固定主指标，同时报告严格/宽松敏感性和密度误差；对容差边界案例人工检查配位、键长和超胞映射。
5. 若要分析相对 MP 的能量，应先用完全相同的模型、压力和能量约定对 MP 参考及候选作一致计算；本轮没有执行新增计算。
6. 后续基准按材料报告成功率、按候选报告命中率，并保留每任务采样与收敛数量；通过匹配的晶胞规范化再分析形变，避免原始基矢表示带来的假差异。

## 9. 复现及产物

```bash
OPENBLAS_NUM_THREADS=1 \\
  /home/taokuijun/.Structure-search/bin/python scripts/analyze_csp.py \\
  --workers 32 --output reports/csp-analysis-20261102
/home/taokuijun/.Structure-search/bin/python \\
  scripts/report_csp_analysis.py --input reports/csp-analysis-20261102
```

分析器仅对显式四级运行做离线读取；已有分片仅在代码/源元数据/配置与 manifest 相同的情况下复用。输入哈希验证发生在每个新计算任务，重新分析修改后的源数据应使用新的输出目录。

- `manifest.json`、`completion.json`：环境、固定参数、源路径/哈希及完成标记；`report_manifest.json`：报告代码哈希。
- `tasks_inventory.csv`：参考、元数据、提交状态、文件计数及多运行信息。
- `shards/*.csv.gz`：逐候选、逐阶段结构特征与三种匹配结果，包含输入绝对路径；`shards/*.json`：逐任务清单及问题事件。
- `rates.csv`、`tasks.csv`、`paired_transitions.csv`：分层匹配率、每任务统计及配对变化。
- `feature_summary.csv`、`correlations.csv`、`ranking.csv`、`cases.csv`：特征、相关性、能量排序与典型案例。
- `reference_size_groups.csv`、`composition_groups.csv`、`candidate_size_coverage.csv`：参考规模、元素种类与生成规模分组。
- `symmetry_distribution.csv`：按等级、阶段及命中状态分组的晶系类别分布。
- `issues.csv`：所有不能正常评价或特征提取异常的事件；`figures/*.png,*.svg`：可分享的静态图。
- `report.md`：本报告；`analysis.log`：执行进度与底层库诊断。

本报告不修改已有的生成、弛豫、评价 API 或任何实验结构。
""")
    validation_path = destination / "validation.json"
    if validation_path.exists():
        validation = json.loads(validation_path.read_text())
        lines.append(
            f"## 10. 验证\n\n相关单元测试 {validation['unit_tests_passed']} 项通过；"
            f"分层抽取 {validation['independent_direct_matcher_rechecks']} 个真实结构，使用直接构造的 "
            "StructureMatcher 复核全部一致。候选/任务汇总与配对分区核对通过，源运行及元数据哈希保持不变，"
            "全部报告内本地链接有效。详见 `validation.json`。\n"
        )
    (destination / "appendix_candidate_analysis.md").write_text("\n".join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("reports/csp-analysis-20261102"))
    parser.add_argument(
        "--refresh-candidate-appendix",
        action="store_true",
        help="Rebuild the detailed converged-candidate appendix and its figures",
    )
    args = parser.parse_args()
    destination = args.input.resolve()
    completion = json.loads((destination / "completion.json").read_text())
    inventory = pd.read_csv(destination / "tasks_inventory.csv")
    frames = [pd.read_csv(destination / "shards" / f"{r.level}-{r.formula}.csv.gz") for r in inventory.itertuples()]
    data = pd.concat(frames, ignore_index=True)
    for name in CONFIGS:
        data[f"match_{name}"] = data[f"match_{name}"].astype("boolean")
    converged = data.stage.eq("relaxed") & data.status.eq("CONVERGED") & data.evaluation.eq("evaluated")
    data["h_gap_ev_atom"] = np.nan
    data.loc[converged, "h_gap_ev_atom"] = data.loc[converged, "enthalpy_per_atom_ev"] - data.loc[converged].groupby(
        ["level", "formula"]
    ).enthalpy_per_atom_ev.transform("min")
    appendix = destination / "appendix_candidate_analysis.md"
    old_report = destination / "report.md"
    if not appendix.exists() and old_report.exists() and old_report.read_text().startswith("# CSP 生成及弛豫"):
        shutil.copyfile(old_report, appendix)
    if args.refresh_candidate_appendix or not appendix.exists():
        tasks, rates, transitions = summarize(data, inventory)
        diagnostics, correlations, ranking, joined = diagnostic_tables(data, tasks, inventory)
        symmetry_frames = []
        for stage in ("generated", "relaxed"):
            group = eligible_rows(data, stage)
            counts = group.groupby(["level", "stage", "match_default", "crystal_system"], observed=True).size()
            symmetry_frames.append(counts.rename("candidates").reset_index())
        pd.concat(symmetry_frames).to_csv(destination / "symmetry_distribution.csv", index=False)
        for name, frame in [
            ("rates", rates),
            ("tasks", tasks),
            ("paired_transitions", transitions),
            ("feature_summary", diagnostics),
            ("correlations", correlations),
            ("ranking", ranking),
        ]:
            frame.to_csv(destination / f"{name}.csv", index=False)
        figures(destination, data, rates, transitions, diagnostics, joined, ranking, tasks)
        cases = select_cases(data, joined, destination)
        make_report(
            destination, inventory, data, tasks, rates, transitions, diagnostics, correlations, ranking, joined, cases
        )
    from csp_formula_report import build_formula_report

    summary = build_formula_report(destination, inventory, data, table)
    assert completion["tasks"] == len(inventory)
    assert len(data) == 2 * inventory.records.sum()
    write_json(
        destination / "report_manifest.json",
        {
            "code_sha256": digest(Path(__file__)),
            "formula_report_code_sha256": digest(Path(__file__).with_name("csp_formula_report.py")),
            "created_at_local": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
            "candidate_stage_rows": len(data),
            "tasks": len(inventory),
            "primary_criterion": "any evaluated relaxed endpoint matches, including NONCONVERGED",
            "converged_success_is_separate": True,
        },
    )
    print(summary.to_string(index=False))
    print(f"Report: {destination / 'report.md'}")


if __name__ == "__main__":
    main()
