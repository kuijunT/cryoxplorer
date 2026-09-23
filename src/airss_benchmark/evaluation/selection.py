"""Select converged relaxation results by their per-atom AIRSS enthalpy."""

from __future__ import annotations

import filecmp
import json
import math
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path


DEFAULT_STRUCTURES_ROOT = Path("data/airss_structures")
DEFAULT_BACKEND = "symmetrix"


@dataclass(frozen=True)
class RankedStructure:
    """One converged RES result with the values used for deterministic ranking."""

    candidate_id: str
    result_path: Path
    enthalpy_ev: float
    atom_count: int

    @property
    def enthalpy_per_atom_ev(self) -> float:
        """Return enthalpy normalized by the number of atoms."""
        return self.enthalpy_ev / self.atom_count


def select_lowest_energy_structures(
    formula: str, n: int, structures_root: Path = DEFAULT_STRUCTURES_ROOT, backend: str = DEFAULT_BACKEND,
    run_id: str | None = None
) -> list[RankedStructure]:
    """Return the lowest-enthalpy ``n`` converged structures for one formula.

    AIRSS stores enthalpy in the RES ``TITL`` line. Ranking uses enthalpy per atom so candidates containing
    different numbers of formula units remain comparable. Explicitly non-converged and archived ``fail/`` results
    are excluded. When ``run_id`` is omitted, the most recently updated complete run is selected.
    """
    if not formula.strip():
        raise ValueError("formula 不能为空。")
    formula = formula.strip()
    if n < 1:
        raise ValueError("n 必须大于 0。")
    run_dir = _resolve_run_dir(formula, structures_root, backend, run_id)
    failed_ids = {path.stem for path in (run_dir / "fail").glob("*.cell")}
    ranked = []
    for result_path in sorted(run_dir.glob("*.res")):
        if result_path.name == "packed.res" or result_path.stem in failed_ids:
            continue
        parsed = _parse_res_result(result_path)
        if parsed is None:
            continue
        enthalpy, atom_count = parsed
        ranked.append(RankedStructure(
            candidate_id=result_path.stem, result_path=result_path.resolve(), enthalpy_ev=enthalpy,
            atom_count=atom_count
        ))
    ranked.sort(key=lambda item: (item.enthalpy_per_atom_ev, item.candidate_id))
    if len(ranked) < n:
        raise ValueError(f"{formula} 的有效收敛结果不足：需要 {n} 个，实际 {len(ranked)} 个（{run_dir}）。")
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


def _resolve_run_dir(formula: str, structures_root: Path, backend: str, run_id: str | None) -> Path:
    backend_dir = structures_root.expanduser().resolve() / formula / "relax" / backend
    if run_id is not None:
        run_dir = backend_dir / run_id
        if not run_dir.is_dir():
            raise FileNotFoundError(f"找不到弛豫运行目录：{run_dir}")
        _require_complete_run(run_dir)
        return run_dir
    if not backend_dir.is_dir():
        raise FileNotFoundError(f"找不到后端弛豫目录：{backend_dir}")
    complete_runs = []
    for run_dir in backend_dir.iterdir():
        if not run_dir.is_dir():
            continue
        try:
            summary = _load_run_summary(run_dir)
            summary_mtime = (run_dir / "summary.json").stat().st_mtime_ns
        except (OSError, RuntimeError):
            continue
        if summary.get("status") == "COMPLETE":
            complete_runs.append((summary_mtime, run_dir.name, run_dir))
    if not complete_runs:
        raise RuntimeError(f"{formula}/{backend} 没有完整的弛豫运行：{backend_dir}")
    return max(complete_runs)[2]


def _require_complete_run(run_dir: Path) -> None:
    summary = _load_run_summary(run_dir)
    if summary.get("status") != "COMPLETE":
        raise RuntimeError(f"弛豫运行尚未完成：{run_dir}（status={summary.get('status')}）")


def _load_run_summary(run_dir: Path) -> dict[str, object]:
    summary_path = run_dir / "summary.json"
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise RuntimeError(f"弛豫运行缺少 summary.json：{run_dir}") from error
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"无法读取弛豫汇总：{summary_path}: {error}") from error
    if not isinstance(summary, dict):
        raise RuntimeError(f"弛豫汇总必须是 JSON 对象：{summary_path}")
    return summary


def _parse_res_result(result_path: Path) -> tuple[float, int] | None:
    try:
        lines = result_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return None
    convergence = None
    title = None
    for line in lines:
        tokens = line.split()
        if tokens[:4] == ["REM", "ML", "Relax", "converged"] and len(tokens) == 5:
            convergence = tokens[4].lower() == "true"
        elif tokens[:1] == ["TITL"] and title is None:
            title = tokens
    if convergence is not True or title is None or len(title) < 8:
        return None
    try:
        enthalpy = float(title[4])
        atom_count = int(title[7])
    except ValueError:
        return None
    if not math.isfinite(enthalpy) or atom_count < 1:
        return None
    return enthalpy, atom_count
