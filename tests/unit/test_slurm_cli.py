import csv
import json
from pathlib import Path

from airss_benchmark.relaxation.config import RelaxationConfig
from airss_benchmark.relaxation.runner import collect_candidate_cells, create_run_id
from airss_benchmark.slurm.cli import _array_batches, main
from airss_benchmark.slurm.scheduler import save_submission


def test_cli_plans_reports_status_and_prints_dry_run(tmp_path: Path, capsys) -> None:
    source = tmp_path / "input.csv"
    seed = tmp_path / "seed.cell"
    structures = tmp_path / "structures"
    plans = tmp_path / "plans"
    seed.write_text("seed\n", encoding="utf-8")
    with source.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=("system_id", "formula"))
        writer.writeheader()
        writer.writerows([{"system_id": "si", "formula": "Si"}, {"system_id": "c", "formula": "C"}])

    assert main([
        "plan", "--csv", str(source), "--candidate-count", "2", "--seed-cell", str(seed),
        "--plan-root", str(plans), "--structures-root", str(structures)
    ]) == 0
    plan_dir = next(plans.iterdir())
    assert main(["status", str(plan_dir)]) == 0
    assert main([
        "submit", str(plan_dir), "--phase", "generation", "--array-concurrency", "3",
        "--partition", "cpu", "--exclude", "cn07", "--dry-run"
    ]) == 0
    output = capsys.readouterr().out
    assert "generation: PLANNED=2" in output
    assert "sbatch --parsable --array=0-1%3" in output
    assert "--partition=cpu" in output
    assert "--exclude=cn07" in output

    for formula in ("C", "Si"):
        generation_dir = structures / formula / "generation"
        generation_dir.mkdir(parents=True)
        for index in range(2):
            (generation_dir / f"{formula}-{index}.cell").write_text("cell\n", encoding="utf-8")
    assert main(["submit", str(plan_dir), "--phase", "relaxation", "--dry-run"]) == 0
    relaxation_output = capsys.readouterr().out
    assert "--array=0-1%20" in relaxation_output
    assert "relaxation-torch_sim.sbatch" in relaxation_output


def test_array_batches_keep_global_indices_with_local_ids_below_slurm_limit() -> None:
    assert _array_batches([0, 1000, 1001, 2001, 2249]) == [
        (0, [0, 1000]), (1001, [1001, 2001]), (2002, [2249])
    ]


def test_submission_batch_options_must_be_positive(tmp_path: Path, capsys) -> None:
    source = tmp_path / "input.csv"
    seed = tmp_path / "seed.cell"
    source.write_text("system_id,formula\nsi,Si\n", encoding="utf-8")
    seed.write_text("seed\n", encoding="utf-8")
    assert main([
        "plan", "--csv", str(source), "--candidate-count", "1", "--seed-cell", str(seed),
        "--plan-root", str(tmp_path / "plans"), "--structures-root", str(tmp_path / "structures")
    ]) == 0
    plan_dir = next((tmp_path / "plans").iterdir())

    assert main([
        "submit", str(plan_dir), "--phase", "generation", "--array-batch-size", "0", "--dry-run"
    ]) == 1
    assert "--array-batch-size" in capsys.readouterr().err


def test_cli_submits_with_sbatch_and_does_not_submit_twice(tmp_path: Path, capsys) -> None:
    source = tmp_path / "input.csv"
    seed = tmp_path / "seed.cell"
    sbatch = tmp_path / "sbatch"
    seed.write_text("seed\n", encoding="utf-8")
    source.write_text("system_id,formula\nsi,Si\n", encoding="utf-8")
    sbatch.write_text("#!/bin/sh\nprintf '12345;test-cluster\\n'\n", encoding="utf-8")
    sbatch.chmod(0o755)
    assert main([
        "plan", "--csv", str(source), "--candidate-count", "2", "--seed-cell", str(seed),
        "--plan-root", str(tmp_path / "plans"), "--structures-root", str(tmp_path / "structures")
    ]) == 0
    plan_dir = next((tmp_path / "plans").iterdir())

    assert main([
        "submit", str(plan_dir), "--phase", "generation", "--sbatch-executable", str(sbatch),
        "--squeue-executable", str(tmp_path / "missing-squeue"),
        "--sacct-executable", str(tmp_path / "missing-sacct")
    ]) == 0
    submission_path = next((plan_dir / "submissions").glob("*.json"))
    submission = json.loads(submission_path.read_text())
    assert submission["job_id"] == "12345"
    assert submission["task_indices"] == [0]
    assert (plan_dir / "scripts" / "generation.sbatch").is_file()

    assert main([
        "submit", str(plan_dir), "--phase", "generation", "--sbatch-executable", str(sbatch),
        "--squeue-executable", str(tmp_path / "missing-squeue"),
        "--sacct-executable", str(tmp_path / "missing-sacct")
    ]) == 0
    assert len(list((plan_dir / "submissions").glob("*.json"))) == 1
    assert "没有符合条件" in capsys.readouterr().out


def test_submit_same_command_resumes_partial_relaxation(tmp_path: Path, capsys) -> None:
    source = tmp_path / "input.csv"
    seed = tmp_path / "seed.cell"
    structures = tmp_path / "structures"
    source.write_text("system_id,formula\nsi,Si\n", encoding="utf-8")
    seed.write_text("seed\n", encoding="utf-8")
    assert main([
        "plan", "--csv", str(source), "--candidate-count", "2", "--seed-cell", str(seed),
        "--plan-root", str(tmp_path / "plans"), "--structures-root", str(structures)
    ]) == 0
    plan_dir = next((tmp_path / "plans").iterdir())
    generation_dir = structures / "Si" / "generation"
    generation_dir.mkdir(parents=True)
    for index in range(2):
        (generation_dir / f"Si-{index}.cell").write_text("cell\n", encoding="utf-8")
    config_dict = json.loads((plan_dir / "plan.json").read_text())["identity"]["relaxation_configs"]["torch_sim"]
    config = RelaxationConfig(**config_dict)
    inputs = collect_candidate_cells(structures / "Si")
    run_dir = structures / "Si" / "relax" / "torch_sim" / create_run_id(config, inputs)
    run_dir.mkdir(parents=True)
    (run_dir / f"{inputs[0].stem}.res").write_text("result\n", encoding="utf-8")
    (run_dir / "summary.json").write_text(json.dumps({
        "status": "PARTIAL", "input_count": 2, "output_count": 1
    }), encoding="utf-8")

    assert main(["submit", str(plan_dir), "--phase", "relaxation", "--dry-run"]) == 0

    command = capsys.readouterr().out.strip().splitlines()[-1]
    assert "--array=0%20" in command
    assert command.endswith(" retry")


def test_cli_retries_only_retryable_indices_and_honors_limit(tmp_path: Path, capsys) -> None:
    source = tmp_path / "input.csv"
    seed = tmp_path / "seed.cell"
    sbatch = tmp_path / "sbatch"
    squeue = tmp_path / "squeue"
    sacct = tmp_path / "sacct"
    seed.write_text("seed\n", encoding="utf-8")
    source.write_text("system_id,formula\nc,C\nsi,Si\n", encoding="utf-8")
    sbatch.write_text("#!/bin/sh\nprintf '101;cluster\\n'\n", encoding="utf-8")
    squeue.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    sacct.write_text(
        "#!/bin/sh\nprintf '100_0|NODE_FAIL\\n100_1|OUT_OF_MEMORY\\n'\n", encoding="utf-8"
    )
    for executable in (sbatch, squeue, sacct):
        executable.chmod(0o755)
    assert main([
        "plan", "--csv", str(source), "--candidate-count", "2", "--seed-cell", str(seed),
        "--plan-root", str(tmp_path / "plans"), "--structures-root", str(tmp_path / "structures")
    ]) == 0
    plan_dir = next((tmp_path / "plans").iterdir())
    save_submission(plan_dir, "generation", None, "100", [0, 1], ["sbatch"])
    assert main([
        "retry", str(plan_dir), "--phase", "generation", "--max-retries", "1",
        "--sbatch-executable", str(sbatch), "--squeue-executable", str(squeue),
        "--sacct-executable", str(sacct)
    ]) == 0
    submissions = sorted((plan_dir / "submissions").glob("*.json"))
    retry_snapshot = next(json.loads(path.read_text()) for path in submissions if "-101-" in path.name)
    assert retry_snapshot["is_retry"]
    assert retry_snapshot["task_indices"] == [0]
    assert retry_snapshot["attempts"] == {"0": 2}
    assert retry_snapshot["command"][-1] == "retry"

    sacct.write_text("#!/bin/sh\nprintf '101_0|NODE_FAIL\\n'\n", encoding="utf-8")
    assert main([
        "retry", str(plan_dir), "--phase", "generation", "--max-retries", "1",
        "--sbatch-executable", str(sbatch), "--squeue-executable", str(squeue),
        "--sacct-executable", str(sacct)
    ]) == 0
    assert len(list((plan_dir / "submissions").glob("*.json"))) == 2
    assert "没有可安全重试" in capsys.readouterr().out


def test_cli_plans_and_previews_all_backends_with_independent_concurrency(tmp_path: Path, capsys) -> None:
    source = tmp_path / "input.csv"
    seed = tmp_path / "seed.cell"
    structures = tmp_path / "structures"
    source.write_text("system_id,formula\nsi,Si\n", encoding="utf-8")
    seed.write_text("seed\n", encoding="utf-8")
    assert main([
        "plan", "--csv", str(source), "--candidate-count", "201", "--seed-cell", str(seed),
        "--plan-root", str(tmp_path / "plans"), "--structures-root", str(structures),
        "--backend", "torch_sim", "--backend", "ase", "--backend", "symmetrix",
        "--batch-size", "torch_sim=8", "--shard-size", "torch_sim=50",
        "--process-chunk-size", "symmetrix=2",
        "--omp-threads", "torch_sim=3", "--omp-threads", "ase=3", "--omp-threads", "symmetrix=3",
        "--pressure-gpa", "symmetrix=0.001"
    ]) == 0
    plan_dir = next((tmp_path / "plans").iterdir())
    configs = json.loads((plan_dir / "plan.json").read_text())["identity"]["relaxation_configs"]
    assert {backend: config["omp_num_threads"] for backend, config in configs.items()} == {
        "ase": 3, "symmetrix": 3, "torch_sim": 3
    }
    assert configs["symmetrix"]["pressure_gpa"] == 0.001
    assert configs["symmetrix"]["process_chunk_size"] == 2
    generation = structures / "Si" / "generation"
    generation.mkdir(parents=True)
    for index in range(201):
        (generation / f"Si-{index:03d}.cell").write_text("cell\n", encoding="utf-8")

    assert main([
        "submit", str(plan_dir), "--phase", "relaxation", "--all-backends", "--dry-run",
        "--backend-concurrency", "torch_sim=40", "--backend-concurrency", "ase=30",
        "--backend-concurrency", "symmetrix=20"
    ]) == 0
    commands = [line for line in capsys.readouterr().out.splitlines() if line.startswith("sbatch ")]

    assert len(commands) == 3
    assert any("relaxation-torch_sim" in command and "%40" in command for command in commands)
    assert any("relaxation-ase" in command and "%30" in command for command in commands)
    assert any("relaxation-symmetrix" in command and "%20" in command for command in commands)
    assert any("--array=0-4%40" in command for command in commands)
