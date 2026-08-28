import csv
import json
from pathlib import Path

from airss_benchmark.relaxation.config import RelaxationConfig
from airss_benchmark.relaxation.runner import collect_candidate_cells, create_run_id
from airss_benchmark.slurm.plan import create_plan
from airss_benchmark.slurm.scheduler import SchedulerQuery, save_submission
from airss_benchmark.slurm.status import inspect_plan, watch_plan
import airss_benchmark.slurm.status as status_module


def make_plan(tmp_path: Path) -> Path:
    source = tmp_path / "input.csv"
    seed = tmp_path / "seed.cell"
    seed.write_text("seed\n", encoding="utf-8")
    with source.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=("system_id", "formula"))
        writer.writeheader()
        writer.writerows([{"system_id": "c", "formula": "C"}, {"system_id": "si", "formula": "Si"}])
    return create_plan([source], 2, seed, ["torch_sim"], tmp_path / "plans", tmp_path / "structures")


def test_inspect_plan_detects_planned_blocked_and_complete_outputs(tmp_path: Path) -> None:
    plan_dir = make_plan(tmp_path)
    structures_root = tmp_path / "structures"
    carbon_generation = structures_root / "C" / "generation"
    silicon_generation = structures_root / "Si" / "generation"
    carbon_generation.mkdir(parents=True)
    silicon_generation.mkdir(parents=True)
    (carbon_generation / "C-one.cell").write_text("one\n", encoding="utf-8")
    for name in ("Si-one.cell", "Si-two.cell"):
        (silicon_generation / name).write_text(name, encoding="utf-8")

    state = inspect_plan(plan_dir)
    by_formula = {task["formula"]: task for task in state["tasks"]}

    assert by_formula["C"]["generation"]["status"] == "BLOCKED"
    assert by_formula["Si"]["generation"]["status"] == "SUCCEEDED"
    assert by_formula["Si"]["relaxation"]["torch_sim"]["status"] == "PLANNED"

    config_dict = json.loads((plan_dir / "plan.json").read_text())["identity"]["relaxation_configs"]["torch_sim"]
    config = RelaxationConfig(**config_dict)
    inputs = collect_candidate_cells(structures_root / "Si")
    run_id = create_run_id(config, inputs)
    run_dir = structures_root / "Si" / "relax" / "torch_sim" / run_id
    run_dir.mkdir(parents=True)
    result_template = "TITL {name} 0 1 -1\nCELL 1 1 1 1 90 90 90\nSFAC Si\nSi 1 0 0 0 1\nEND\n"
    (run_dir / f"{inputs[0].stem}.res").write_text(result_template.format(name=inputs[0].stem), encoding="utf-8")
    (run_dir / "summary.json").write_text(json.dumps({
        "status": "PARTIAL", "input_count": 2, "output_count": 1
    }), encoding="utf-8")
    partial = inspect_plan(plan_dir)
    by_formula = {task["formula"]: task for task in partial["tasks"]}
    assert by_formula["Si"]["relaxation"]["torch_sim"]["status"] == "RETRYABLE"

    (run_dir / f"{inputs[1].stem}.res").write_text(result_template.format(name=inputs[1].stem), encoding="utf-8")
    (run_dir / "summary.json").write_text(json.dumps({
        "status": "COMPLETE", "input_count": 2, "output_count": 2
    }), encoding="utf-8")

    refreshed = inspect_plan(plan_dir)
    by_formula = {task["formula"]: task for task in refreshed["tasks"]}
    assert by_formula["Si"]["relaxation"]["torch_sim"]["status"] == "SUCCEEDED"
    assert (plan_dir / "state.json").is_file()


def test_inspect_plan_merges_array_states_and_preserves_complete_output(tmp_path: Path, monkeypatch) -> None:
    plan_dir = make_plan(tmp_path)
    structures_root = tmp_path / "structures"
    carbon_generation = structures_root / "C" / "generation"
    silicon_generation = structures_root / "Si" / "generation"
    carbon_generation.mkdir(parents=True)
    silicon_generation.mkdir(parents=True)
    (carbon_generation / "C-partial.cell").write_text("partial\n", encoding="utf-8")
    for index in range(2):
        (silicon_generation / f"Si-{index}.cell").write_text("complete\n", encoding="utf-8")
    save_submission(plan_dir, "generation", None, "42", [0, 1], ["sbatch"])
    monkeypatch.setattr(
        status_module, "query_jobs", lambda *args: SchedulerQuery({"42_0": "RUNNING", "42_1": "PENDING"})
    )

    state = inspect_plan(plan_dir)
    by_formula = {task["formula"]: task for task in state["tasks"]}

    assert by_formula["C"]["generation"]["status"] == "RUNNING"
    assert by_formula["C"]["generation"]["job_id"] == "42"
    assert by_formula["Si"]["generation"]["status"] == "SUCCEEDED"

    updates = []
    watched = watch_plan(plan_dir, interval=0.001, max_polls=1, on_update=updates.append)
    assert len(updates) == 1
    assert watched["tasks"][0]["generation"]["status"] == "RUNNING"


def test_completed_job_waits_for_output_visibility(tmp_path: Path, monkeypatch) -> None:
    plan_dir = make_plan(tmp_path)
    save_submission(plan_dir, "generation", None, "42", [0], ["sbatch"])
    monkeypatch.setattr(status_module, "query_jobs", lambda *args: SchedulerQuery({"42_0": "COMPLETED"}))

    state = inspect_plan(plan_dir)
    generation = state["tasks"][0]["generation"]

    assert generation["status"] == "UNKNOWN"
    assert generation["completed_without_output_at"]
    assert "waiting for output visibility" in generation["reason"]


def test_interrupted_working_results_without_summary_are_retryable(tmp_path: Path) -> None:
    plan_dir = make_plan(tmp_path)
    structures_root = tmp_path / "structures"
    generation = structures_root / "C" / "generation"
    generation.mkdir(parents=True)
    for index in range(2):
        (generation / f"C-{index}.cell").write_text("cell\n", encoding="utf-8")
    config_dict = json.loads((plan_dir / "plan.json").read_text())["identity"]["relaxation_configs"]["torch_sim"]
    config = RelaxationConfig(**config_dict)
    inputs = collect_candidate_cells(structures_root / "C")
    run_dir = structures_root / "C" / "relax" / "torch_sim" / create_run_id(config, inputs)
    working = run_dir / ".working"
    working.mkdir(parents=True)
    candidate_id = inputs[0].stem
    result = f"TITL {candidate_id} 0 1 -1\nCELL 1 1 1 1 90 90 90\nSFAC C\nC 1 0 0 0 1\nEND\n"
    (working / f"{candidate_id}.res").write_text(result, encoding="utf-8")
    (run_dir / "run.json").write_text(json.dumps({"status": "RUNNING"}), encoding="utf-8")

    state = inspect_plan(plan_dir)
    carbon = next(task for task in state["tasks"] if task["formula"] == "C")

    assert carbon["relaxation"]["torch_sim"]["status"] == "RETRYABLE"
    assert "1/2 valid results" in carbon["relaxation"]["torch_sim"]["reason"]
