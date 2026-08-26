import csv
import json
from pathlib import Path

import pytest

from airss_benchmark.slurm.plan import create_plan, load_plan, load_tasks


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=("system_id", "formula", "difficulty", "material_id"))
        writer.writeheader()
        writer.writerows(rows)


def test_create_plan_deduplicates_formulas_and_is_idempotent(tmp_path: Path) -> None:
    first = tmp_path / "L1.csv"
    second = tmp_path / "L3.csv"
    seed = tmp_path / "seed.cell"
    seed.write_text("#NFORM=1\n", encoding="utf-8")
    write_csv(first, [
        {"system_id": "si-1", "formula": "Si2", "difficulty": "L1", "material_id": "mp-1"},
        {"system_id": "tio2-1", "formula": "TiO2", "difficulty": "L1", "material_id": "mp-2"},
    ])
    write_csv(second, [
        {"system_id": "si-2", "formula": "Si", "difficulty": "L3", "material_id": "mp-3"},
    ])

    plan_dir = create_plan([first, second], 10, seed, ["torch_sim"], tmp_path / "plans", tmp_path / "structures")
    repeated = create_plan([first, second], 10, seed, ["torch_sim"], tmp_path / "plans", tmp_path / "structures")
    tasks = load_tasks(plan_dir)

    assert repeated == plan_dir
    assert [task["formula"] for task in tasks] == ["Si", "TiO2"]
    assert tasks[0]["system_ids"] == ["si-1", "si-2"]
    assert tasks[0]["difficulties"] == ["L1", "L3"]
    assert len(list((plan_dir / "inputs").glob("*.csv"))) == 2
    assert json.loads((plan_dir / "plan.json").read_text())["plan_id"] == plan_dir.name
    activation_script = load_plan(plan_dir)["identity"]["activation_script"]
    assert activation_script == "/home/taokuijun/.Structure-search/bin/activate"


def test_create_plan_rejects_conflicting_system_id(tmp_path: Path) -> None:
    source = tmp_path / "input.csv"
    seed = tmp_path / "seed.cell"
    seed.write_text("seed\n", encoding="utf-8")
    write_csv(source, [
        {"system_id": "same", "formula": "Si", "difficulty": "L1", "material_id": "mp-1"},
        {"system_id": "same", "formula": "C", "difficulty": "L1", "material_id": "mp-1"},
    ])

    with pytest.raises(ValueError, match="冲突"):
        create_plan([source], 2, seed, ["torch_sim"], tmp_path / "plans")
