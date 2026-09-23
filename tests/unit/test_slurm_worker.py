import csv
from pathlib import Path
from types import SimpleNamespace

import airss_benchmark.slurm.worker as worker_module
from airss_benchmark.slurm.plan import create_plan
from airss_benchmark.slurm.templates import write_job_scripts


def make_plan(tmp_path: Path) -> Path:
    source = tmp_path / "input.csv"
    seed = tmp_path / "seed.cell"
    activate = tmp_path / "activate"
    seed.write_text("seed\n", encoding="utf-8")
    activate.write_text("# test activation\n", encoding="utf-8")
    with source.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=("system_id", "formula"))
        writer.writeheader()
        writer.writerow({"system_id": "si", "formula": "Si"})
    return create_plan(
        [source], 2, seed, ["torch_sim"], tmp_path / "plans", tmp_path / "structures", activate
    )


def test_write_job_scripts_uses_worker_and_activation_script(tmp_path: Path) -> None:
    plan_dir = make_plan(tmp_path)

    scripts = write_job_scripts(plan_dir)
    generation = scripts["generation"].read_text(encoding="utf-8")
    relaxation = scripts["relaxation:torch_sim"].read_text(encoding="utf-8")

    assert f"source {tmp_path / 'activate'}" in generation
    assert "--phase generation" in generation
    assert "--phase relaxation --backend torch_sim" in relaxation
    assert "SLURM_ARRAY_TASK_ID" in generation
    assert "#SBATCH --signal=B:TERM@60" not in generation
    assert "#SBATCH --signal=B:TERM@60" in relaxation
    assert "exec python -m airss_benchmark.slurm.cli worker" in relaxation
    for script in (generation, relaxation):
        if script == generation:
            assert 'airss_cpus="${SLURM_CPUS_PER_TASK:-1}"' in script
        else:
            assert 'airss_cpus="1"' in script
        assert 'export OMP_NUM_THREADS="$airss_cpus"' in script
        assert "export MKL_NUM_THREADS=1" in script
        assert "export OPENBLAS_NUM_THREADS=1" in script
        assert "export NUMEXPR_NUM_THREADS=1" in script
        assert 'grep "^Cpus_allowed_list:" /proc/self/status || true' in script


def test_worker_dispatches_generation_by_stable_index(tmp_path: Path, monkeypatch) -> None:
    plan_dir = make_plan(tmp_path)
    captured = {}

    def fake_generation_main(arguments):
        captured["arguments"] = arguments
        formula = arguments[arguments.index("--formula") + 1]
        count = int(arguments[arguments.index("--count") + 1])
        output_dir = Path(arguments[arguments.index("--output-dir") + 1])
        generation_dir = output_dir / formula / "generation"
        generation_dir.mkdir(parents=True)
        for index in range(count):
            (generation_dir / f"{formula}-{index}.cell").write_text("candidate\n", encoding="utf-8")
        return 0

    monkeypatch.setattr(worker_module, "generation_main", fake_generation_main)

    assert worker_module.run_worker(plan_dir, "generation", 0) == 0
    assert captured["arguments"][:4] == ["--formula", "Si", "--count", "2"]
    assert len(list((tmp_path / "structures" / "Si" / "generation").glob("*.cell"))) == 2
    assert not list((tmp_path / "structures" / ".staging" / plan_dir.name).glob("Si-job-*"))


def test_worker_dispatches_relaxation_with_snapshotted_config(tmp_path: Path, monkeypatch) -> None:
    plan_dir = make_plan(tmp_path)
    captured = {}

    def fake_relax_formula_shard(
        formula, structures_root, config, shard_index, shard_count, start, stop, retry_incomplete=False
    ):
        captured.update({"formula": formula, "structures_root": structures_root, "config": config})
        captured.update({"shard_index": shard_index, "shard_count": shard_count, "start": start, "stop": stop})
        captured["retry_incomplete"] = retry_incomplete
        return SimpleNamespace(
            success=True, skipped=False, output_count=2, input_count=2, run_id="run-test", error=""
        )

    monkeypatch.setattr(worker_module, "relax_formula_shard", fake_relax_formula_shard)

    assert worker_module.run_worker(plan_dir, "relaxation", 0, "torch_sim") == 0
    assert captured["formula"] == "Si"
    assert captured["structures_root"] == tmp_path / "structures"
    assert captured["config"].backend == "torch_sim"
    assert (captured["shard_index"], captured["shard_count"]) == (0, 1)
    assert (captured["start"], captured["stop"]) == (0, 2)
    assert not captured["retry_incomplete"]


def test_generation_retry_archives_failed_staging_before_atomic_publish(
    tmp_path: Path, monkeypatch
) -> None:
    plan_dir = make_plan(tmp_path)
    calls = 0

    def fake_generation_main(arguments):
        nonlocal calls
        calls += 1
        formula = arguments[arguments.index("--formula") + 1]
        output_dir = Path(arguments[arguments.index("--output-dir") + 1])
        generation_dir = output_dir / formula / "generation"
        generation_dir.mkdir(parents=True)
        count = 1 if calls == 1 else 2
        for index in range(count):
            (generation_dir / f"{formula}-{index}.cell").write_text("candidate\n", encoding="utf-8")
        return 1 if calls == 1 else 0

    monkeypatch.setattr(worker_module, "generation_main", fake_generation_main)

    assert worker_module.run_worker(plan_dir, "generation", 0) == 1
    assert not (tmp_path / "structures" / "Si").exists()
    staging = tmp_path / "structures" / ".staging" / plan_dir.name
    assert len(list(staging.glob("Si-job-*"))) == 1

    assert worker_module.run_worker(plan_dir, "generation", 0, retry_incomplete=True) == 0
    archive = tmp_path / "structures" / ".failed" / plan_dir.name / "generation" / "Si"
    assert len(list(archive.glob("Si-job-*"))) == 1
    assert len(list((tmp_path / "structures" / "Si" / "generation").glob("*.cell"))) == 2
