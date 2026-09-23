import json
import os
from pathlib import Path

import pytest

from airss_benchmark.evaluation import copy_selected_structures, select_lowest_energy_structures


def write_result(run_dir: Path, candidate_id: str, enthalpy: float, atom_count: int, converged: bool = True) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / f"{candidate_id}.res").write_text(
        f"TITL {candidate_id} 0.001 10 {enthalpy} 0 0 {atom_count} (P1) n - 1\n"
        f"REM ML Relax converged {converged}\nCELL 1.0 1 1 1 90 90 90\nSFAC Si\nSi 1 0 0 0 1\nEND\n",
        encoding="utf-8"
    )


def complete_run(root: Path, formula: str = "Si", backend: str = "symmetrix", run_id: str = "run-a") -> Path:
    run_dir = root / formula / "relax" / backend / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "summary.json").write_text(json.dumps({"status": "COMPLETE"}), encoding="utf-8")
    return run_dir


def test_selects_lowest_converged_results_by_enthalpy_per_atom(tmp_path: Path) -> None:
    run_dir = complete_run(tmp_path)
    write_result(run_dir, "Si-a", -4.0, 2)
    write_result(run_dir, "Si-b", -3.0, 1)
    write_result(run_dir, "Si-c", -10.0, 10)
    write_result(run_dir, "Si-not-converged", -100.0, 1, converged=False)
    write_result(run_dir, "Si-archived", -20.0, 1)
    (run_dir / "fail").mkdir()
    (run_dir / "fail" / "Si-archived.cell").write_text("failed\n", encoding="utf-8")

    selected = select_lowest_energy_structures("Si", 2, tmp_path, run_id="run-a")

    assert [item.candidate_id for item in selected] == ["Si-b", "Si-a"]
    assert [item.enthalpy_per_atom_ev for item in selected] == [-3.0, -2.0]


def test_selects_most_recent_complete_run(tmp_path: Path) -> None:
    old_run = complete_run(tmp_path, run_id="old")
    write_result(old_run, "Si-old", -2.0, 1)
    new_run = complete_run(tmp_path, run_id="new")
    write_result(new_run, "Si-new", -3.0, 1)
    old_mtime = (old_run / "summary.json").stat().st_mtime_ns
    os.utime(new_run / "summary.json", ns=(old_mtime + 2_000_000_000, old_mtime + 2_000_000_000))

    selected = select_lowest_energy_structures("Si", 1, tmp_path)

    assert selected[0].candidate_id == "Si-new"


def test_rejects_invalid_count_and_insufficient_results(tmp_path: Path) -> None:
    run_dir = complete_run(tmp_path)
    write_result(run_dir, "Si-a", -1.0, 1)

    with pytest.raises(ValueError, match="n 必须大于 0"):
        select_lowest_energy_structures("Si", 0, tmp_path)
    with pytest.raises(ValueError, match="有效收敛结果不足"):
        select_lowest_energy_structures("Si", 2, tmp_path)


def test_requires_complete_run(tmp_path: Path) -> None:
    run_dir = complete_run(tmp_path)
    (run_dir / "summary.json").write_text(json.dumps({"status": "PARTIAL"}), encoding="utf-8")

    with pytest.raises(RuntimeError, match="尚未完成"):
        select_lowest_energy_structures("Si", 1, tmp_path, run_id="run-a")


def test_rejects_non_object_run_summary(tmp_path: Path) -> None:
    run_dir = complete_run(tmp_path)
    (run_dir / "summary.json").write_text("[]", encoding="utf-8")

    with pytest.raises(RuntimeError, match="必须是 JSON 对象"):
        select_lowest_energy_structures("Si", 1, tmp_path, run_id="run-a")


def test_copies_selected_structures_and_keeps_sources(tmp_path: Path) -> None:
    run_dir = complete_run(tmp_path)
    write_result(run_dir, "Si-a", -2.0, 1)
    write_result(run_dir, "Si-b", -1.0, 1)
    selected = select_lowest_energy_structures("Si", 2, tmp_path, run_id="run-a")
    destination = tmp_path / "exports" / "top-2"

    copied = copy_selected_structures(selected, destination)
    copied_again = copy_selected_structures(selected, destination)

    assert copied == copied_again
    assert [path.name for path in copied] == ["Si-a.res", "Si-b.res"]
    assert all(path.is_file() for path in copied)
    assert all(item.result_path.is_file() for item in selected)
    assert copied[0].read_bytes() == selected[0].result_path.read_bytes()


def test_copy_rejects_conflict_before_copying_any_file(tmp_path: Path) -> None:
    run_dir = complete_run(tmp_path)
    write_result(run_dir, "Si-a", -2.0, 1)
    write_result(run_dir, "Si-b", -1.0, 1)
    selected = select_lowest_energy_structures("Si", 2, tmp_path, run_id="run-a")
    destination = tmp_path / "exports"
    destination.mkdir()
    (destination / "Si-b.res").write_text("different\n", encoding="utf-8")

    with pytest.raises(FileExistsError, match="内容不同"):
        copy_selected_structures(selected, destination)

    assert not (destination / "Si-a.res").exists()
