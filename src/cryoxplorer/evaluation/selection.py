"""Select converged relaxation results by their per-atom AIRSS enthalpy."""

from __future__ import annotations

import filecmp
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from cryoxplorer.records import artifact_path, candidate_records, read_run


@dataclass(frozen=True)
class RankedStructure:
    """One converged RES result with the values used for deterministic ranking."""

    candidate_id: str
    result_path: Path
    enthalpy_ev: float
    atom_count: int
    task_id: str | None = None
    composition: str | None = None

    @property
    def enthalpy_per_atom_ev(self) -> float:
        """Return enthalpy normalized by the number of atoms."""
        return self.enthalpy_ev / self.atom_count


def select_lowest_energy_structures(formula: str, n: int, run: Path) -> list[RankedStructure]:
    """Rank verified converged commits from an explicit run, including a running/partial run."""
    if n < 1:
        raise ValueError("n 必须大于 0。")
    run = run.expanduser().resolve()
    manifest = read_run(run)
    if "tasks" in manifest["spec"]:
        raise ValueError("Use task selection with an explicit task_id")
    if formula not in manifest["spec"]["formulas"]:
        raise ValueError(f"Formula is not in run: {formula}")
    ranked = [
        RankedStructure(
            row["candidate_id"], artifact_path(run / formula, row["result_path"]), row["energy_ev"], row["atom_count"]
        )
        for row in candidate_records(run / formula)
        if row["status"] == "CONVERGED"
    ]
    ranked.sort(key=lambda row: (row.enthalpy_per_atom_ev, row.candidate_id))
    if len(ranked) < n:
        raise ValueError(f"{formula} 的有效收敛结果不足：需要 {n} 个，实际 {len(ranked)} 个。")
    return ranked[:n]


def copy_selected_structures(selected: Iterable[RankedStructure], destination: Path) -> list[Path]:
    """Copy selected RES files into ``destination`` without modifying their source run."""
    destination = destination.expanduser().resolve()
    if destination.exists() and not destination.is_dir():
        raise NotADirectoryError(f"复制目标不是目录：{destination}")
    copies = []
    planned_targets: dict[Path, Path] = {}
    for item in selected:
        source = item.result_path.expanduser().resolve()
        if not source.is_file():
            raise FileNotFoundError(f"找不到待复制的结构文件：{source}")
        target = destination / source.name
        if source == target:
            raise ValueError(f"复制目标与源文件相同：{source}")
        previous_source = planned_targets.get(target)
        if previous_source is not None and previous_source != source:
            raise FileExistsError(f"多个源文件将复制到同一目标：{target}")
        planned_targets[target] = source
        if target.exists() and (not target.is_file() or not filecmp.cmp(source, target, shallow=False)):
            raise FileExistsError(f"复制目标已存在且内容不同：{target}")
        copies.append((source, target))
    destination.mkdir(parents=True, exist_ok=True)
    for source, target in copies:
        if not target.exists():
            shutil.copy2(source, target)
    return [target.resolve() for _, target in copies]


def select_task_structures(task_id: str, n: int, run: Path, *, composition: str | None = None) -> list[RankedStructure]:
    """Select within one actual reduced composition; cross-composition energy ranking is undefined."""
    from pymatgen.core import Composition

    if n < 1:
        raise ValueError("n must be positive")
    manifest = read_run(run)
    if task_id not in manifest["spec"].get("tasks", {}):
        raise ValueError("Task ID is not in run")
    rows = [row for row in candidate_records(run / task_id) if row["status"] == "CONVERGED"]
    groups = {row["reduced_formula"] for row in rows}
    selected = Composition(composition).reduced_formula if composition is not None else None
    if selected is None and len(groups) > 1:
        raise ValueError("Cross-composition energy ranking is not applicable; specify --composition")
    ranked = [
        RankedStructure(
            row["candidate_id"],
            artifact_path(run / task_id, row["result_path"]),
            row["energy_ev"],
            row["atom_count"],
            task_id,
            row["reduced_formula"],
        )
        for row in rows
        if selected is None or row["reduced_formula"] == selected
    ]
    ranked.sort(key=lambda row: (row.enthalpy_per_atom_ev, row.candidate_id))
    if len(ranked) < n:
        raise ValueError(f"Not enough converged candidates in the requested composition: {len(ranked)} < {n}")
    return ranked[:n]
