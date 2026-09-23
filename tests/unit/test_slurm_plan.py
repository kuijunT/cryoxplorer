import csv
import json
from pathlib import Path

import pytest

from airss_benchmark.slurm.plan import create_plan, load_plan, load_relaxation_tasks, load_tasks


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
    relaxation_tasks = load_relaxation_tasks(plan_dir, "torch_sim")
    assert len(relaxation_tasks) == 2
    assert relaxation_tasks[0]["formula"] == "Si"
    assert (relaxation_tasks[0]["start"], relaxation_tasks[0]["stop"]) == (0, 10)


def test_create_plan_flattens_parenthesized_formula_for_airss(tmp_path: Path) -> None:
    source = tmp_path / "input.csv"
    seed = tmp_path / "seed.cell"
    seed.write_text("seed\n", encoding="utf-8")
    write_csv(source, [{"system_id": "ca", "formula": "Ca(CdP)2", "difficulty": "L3", "material_id": "mp-1"}])

    plan_dir = create_plan([source], 2, seed, ["torch_sim"], tmp_path / "plans")

    assert load_tasks(plan_dir)[0]["formula"] == "CaCd2P2"


def test_plan_splits_each_formula_into_deterministic_relaxation_shards(tmp_path: Path) -> None:
    source = tmp_path / "input.csv"
    seed = tmp_path / "seed.cell"
    seed.write_text("seed\n", encoding="utf-8")
    write_csv(source, [{"system_id": "si", "formula": "Si", "difficulty": "L1", "material_id": "mp-1"}])

    plan_dir = create_plan([source], 250, seed, ["torch_sim", "ase"], tmp_path / "plans")

    for backend in ("torch_sim", "ase"):
        tasks = load_relaxation_tasks(plan_dir, backend)
        assert [(task["start"], task["stop"]) for task in tasks] == [(0, 100), (100, 200), (200, 250)]
        assert [task["shard_index"] for task in tasks] == [0, 1, 2]


def test_create_plan_applies_backend_omp_thread_overrides(tmp_path: Path) -> None:
    source = tmp_path / "input.csv"
    seed = tmp_path / "seed.cell"
    seed.write_text("seed\n", encoding="utf-8")
    write_csv(source, [{"system_id": "si", "formula": "Si", "difficulty": "L1", "material_id": "mp-1"}])

    plan_dir = create_plan(
        [source], 10, seed, ["torch_sim", "ase"], tmp_path / "plans", omp_threads={"torch_sim": 3, "ase": 4}
    )
    configs = load_plan(plan_dir)["identity"]["relaxation_configs"]

    assert configs["torch_sim"]["omp_num_threads"] == 3
    assert configs["ase"]["omp_num_threads"] == 4


def test_create_plan_applies_backend_pressure_override(tmp_path: Path) -> None:
    source = tmp_path / "input.csv"
    seed = tmp_path / "seed.cell"
    seed.write_text("seed\n", encoding="utf-8")
    write_csv(source, [{"system_id": "si", "formula": "Si", "difficulty": "L1", "material_id": "mp-1"}])

    plan_dir = create_plan(
        [source], 10, seed, ["symmetrix"], tmp_path / "plans", pressures_gpa={"symmetrix": 0.001}
    )

    config = load_plan(plan_dir)["identity"]["relaxation_configs"]["symmetrix"]
    assert config["pressure_gpa"] == 0.001


def test_create_plan_applies_backend_process_chunk_override(tmp_path: Path) -> None:
    source = tmp_path / "input.csv"
    seed = tmp_path / "seed.cell"
    seed.write_text("seed\n", encoding="utf-8")
    write_csv(source, [{"system_id": "si", "formula": "Si", "difficulty": "L1", "material_id": "mp-1"}])

    plan_dir = create_plan(
        [source], 10, seed, ["symmetrix"], tmp_path / "plans", process_chunk_sizes={"symmetrix": 2}
    )

    config = load_plan(plan_dir)["identity"]["relaxation_configs"]["symmetrix"]
    assert config["process_chunk_size"] == 2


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
