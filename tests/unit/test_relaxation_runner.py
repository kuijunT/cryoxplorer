import json
import os
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from airss_benchmark.relaxation import (
    RelaxationConfig,
    build_ap_relax_command,
    build_relaxation_environment,
    collect_candidate_cells,
    create_run_id,
    relax_formula,
    relax_formula_shard,
    relax_formulas,
)
from airss_benchmark.relaxation.runner import validate_relaxation_result


def write_candidates(root: Path, formula: str, names: list[str]) -> Path:
    generation_dir = root / formula / "generation"
    generation_dir.mkdir(parents=True)
    for name in names:
        (generation_dir / f"{name}.cell").write_text(f"structure {name}\n", encoding="utf-8")
    (generation_dir / f"{formula}-ignored-orig.cell").write_text("original\n", encoding="utf-8")
    return root / formula


def write_fake_ap(path: Path) -> None:
    path.write_text(
        """#!/bin/sh
if [ "$1" = "--version" ]; then
    printf 'fake-ap 1.0\n'
    exit 0
fi
workdir=""
pack=0
while [ "$#" -gt 0 ]; do
    case "$1" in
        --workdir) workdir="$2"; shift 2 ;;
        --pack) pack=1; shift ;;
        *) shift ;;
    esac
done
for cell in "$workdir"/inputs/*.cell; do
    name=$(basename "$cell" .cell)
    case "$name" in
        *-missing) ;;
        *) printf 'TITL %s 0 1 -1\nREM ML Relax status converged\nREM ML Relax converged True\nREM ML Relax steps 7\nCELL 1 1 1 1 90 90 90\nSFAC Si\nSi 1 0 0 0 1\nEND\n' \
            "$name" > "$workdir/$name.res"; printf 'trajectory\n' > "$workdir/$name.traj"; \
            printf 'structure\n' > "$workdir/$name.extxyz" ;;
    esac
done
[ "$pack" -eq 1 ] && printf 'packed\n' > "$workdir/packed.res"
exit 0
""",
        encoding="utf-8",
    )
    path.chmod(0o755)


def write_fail_fake_ap(path: Path) -> None:
    path.write_text(
        """#!/bin/sh
if [ "$1" = "--version" ]; then printf 'fail-fake-ap 1.0\\n'; exit 0; fi
workdir=""
while [ "$#" -gt 0 ]; do
    case "$1" in --workdir) workdir="$2"; shift 2 ;; *) shift ;; esac
done
for cell in "$workdir"/inputs/*.cell; do
    name=$(basename "$cell" .cell)
    case "$name" in
        *-diverge) printf 'FIRE: 1 00:00:00 1.0e20 1.0e20\\nComplexWarning\\n'; exit 9 ;;
        *) printf 'TITL %s 0 1 -1\\nREM ML Relax converged False\\nCELL 1 1 1 1 90 90 90\\nSFAC Si\\nSi 1 0 0 0 1\\nEND\\n' \\
            "$name" > "$workdir/$name.res" ;;
    esac
done
exit 0
""",
        encoding="utf-8",
    )
    path.chmod(0o755)


def write_resume_fake_ap(path: Path, calls_path: Path) -> None:
    path.write_text(
        f"""#!/bin/sh
if [ "$1" = "--version" ]; then printf 'resume-fake-ap 1.0\n'; exit 0; fi
workdir=""
while [ "$#" -gt 0 ]; do
    case "$1" in --workdir) workdir="$2"; shift 2 ;; *) shift ;; esac
done
call=1
[ -f "{calls_path}" ] && call=2
for cell in "$workdir"/inputs/*.cell; do
    name=$(basename "$cell" .cell)
    printf '%s:%s\n' "$call" "$name" >> "{calls_path}"
    if [ "$call" -eq 2 ]; then
        printf 'TITL %s 0 1 -1\nCELL 1 1 1 1 90 90 90\nSFAC Si\nSi 1 0 0 0 1\nEND\n' "$name" > "$workdir/$name.res"
    elif [ "$name" != "Si-004" ] && [ "$name" != "Si-005" ]; then
        printf 'TITL %s 0 1 -1\nCELL 1 1 1 1 90 90 90\nSFAC Si\nSi 1 0 0 0 1\nEND\n' "$name" > "$workdir/$name.res"
    fi
done
exit 0
""",
        encoding="utf-8",
    )
    path.chmod(0o755)


def write_interrupt_fake_ap(path: Path, marker: Path) -> None:
    path.write_text(
        f"""#!/bin/sh
if [ "$1" = "--version" ]; then printf 'interrupt-fake-ap 1.0\n'; exit 0; fi
workdir=""
while [ "$#" -gt 0 ]; do
    case "$1" in --workdir) workdir="$2"; shift 2 ;; *) shift ;; esac
done
for cell in "$workdir"/inputs/*.cell; do
    name=$(basename "$cell" .cell)
    case "$name" in
        Si-004) touch "{marker}"; sleep 300 ;;
        *) printf 'TITL %s 0 1 -1\nCELL 1 1 1 1 90 90 90\nSFAC Si\nSi 1 0 0 0 1\nEND\n' \
            "$name" > "$workdir/$name.res" ;;
    esac
done
""",
        encoding="utf-8",
    )
    path.chmod(0o755)


def test_collect_candidate_cells_excludes_originals(tmp_path: Path) -> None:
    formula_dir = write_candidates(tmp_path, "Si", ["Si-001", "Si-002"])

    candidates = collect_candidate_cells(formula_dir)

    assert [path.stem for path in candidates] == ["Si-001", "Si-002"]


def test_create_run_id_depends_on_parameters_and_file_content(tmp_path: Path) -> None:
    formula_dir = write_candidates(tmp_path, "Si", ["Si-001"])
    [candidate] = collect_candidate_cells(formula_dir)
    config = RelaxationConfig(backend="torch_sim", calculator="torch-sim:mace:model")
    first = create_run_id(config, [candidate])

    assert create_run_id(config, [candidate]) == first
    candidate.write_text("changed\n", encoding="utf-8")
    assert create_run_id(config, [candidate]) != first


def test_build_command_maps_only_supported_torch_options(tmp_path: Path) -> None:
    config = RelaxationConfig(
        backend="torch_sim", calculator="torch-sim:mace:model", device="cpu", batch_size=4, pack=False
    )

    command = build_ap_relax_command(config, tmp_path, "/bin/ap")

    assert command[:3] == ["/bin/ap", "run", "relax"]
    assert command[command.index("--cell") + 1] == "inputs/*.cell"
    assert command[command.index("--batch-size") + 1] == "4"
    assert command[command.index("--device") + 1] == "cpu"
    assert "--pack" not in command


def test_build_environment_does_not_modify_parent(monkeypatch) -> None:
    monkeypatch.setenv("OMP_NUM_THREADS", "2")
    monkeypatch.setenv("SLURM_JOB_ID", "549260")
    monkeypatch.setenv("SLURM_ARRAY_JOB_ID", "549259")
    monkeypatch.setenv("SLURM_ARRAY_TASK_ID", "2")
    config = RelaxationConfig(
        backend="symmetrix", calculator="ase:symmetrix:model", omp_num_threads=8, mkl_num_threads=4,
        symmetrix_cache="cache"
    )

    environment = build_relaxation_environment(config)

    assert environment["OMP_NUM_THREADS"] == "8"
    assert environment["MKL_NUM_THREADS"] == "4"
    assert environment["AIRSSPY_SYMMETRIX_CACHE"].endswith("/cache/549259_2")
    assert environment["SYMMETRIX_JIT_CACHE"] == "/tmp/taokuijun-airss-symmetrix-cache/execution-jit"
    assert environment["SLURM_JOB_ID"] == "549259_2"
    assert os.environ["OMP_NUM_THREADS"] == "2"
    assert os.environ["SLURM_JOB_ID"] == "549260"


def test_relax_formula_copies_inputs_writes_snapshot_and_skips_complete_run(tmp_path: Path) -> None:
    structures_root = tmp_path / "structures"
    formula_dir = write_candidates(structures_root, "Si", ["Si-001", "Si-002"])
    fake_ap = tmp_path / "ap"
    write_fake_ap(fake_ap)
    config = RelaxationConfig(backend="torch_sim", calculator="torch-sim:mace:model", batch_size=2)

    result = relax_formula("Si", structures_root, config, str(fake_ap))
    repeated = relax_formula("Si", structures_root, config, str(fake_ap))

    assert result.success
    assert result.output_count == 2
    assert repeated.success and repeated.skipped
    assert result.run_dir.parent == formula_dir / "relax" / "torch_sim"
    assert not (result.run_dir / ".working").exists()
    assert not list(result.run_dir.glob("*.extxyz"))
    assert not list(result.run_dir.glob("*.traj"))
    assert (formula_dir / "generation" / "Si-001.cell").read_text() == "structure Si-001\n"
    assert (result.run_dir / "packed.res").is_file()
    run_record = json.loads((result.run_dir / "run.json").read_text(encoding="utf-8"))
    summary = json.loads((result.run_dir / "summary.json").read_text(encoding="utf-8"))
    assert run_record["environment"]["ap_version"] == "fake-ap 1.0"
    assert summary["status"] == "COMPLETE"
    assert summary["elapsed_seconds"] >= 0
    assert summary["cumulative_elapsed_seconds"] == summary["elapsed_seconds"]
    assert summary["attempt_count"] == 1
    assert summary["average_seconds_per_structure"] == pytest.approx(summary["elapsed_seconds"] / 2, abs=1e-6)
    assert summary["cpu_seconds"] >= 0
    assert summary["cpu_core_hours"] >= 0
    assert summary["allocated_cpus"] >= 1
    assert summary["peak_rss_mb"] >= 0
    assert summary["batch_size"] == 2
    assert summary["success_rate"] == 1.0
    assert summary["retry_count"] == 0
    assert summary["optimization_step_count"] == 2
    assert summary["average_optimization_steps"] == 7
    assert summary["converged_count"] == 2
    assert summary["convergence_rate"] == 1.0


def test_relax_formula_keep_preserves_all_per_structure_artifacts(tmp_path: Path) -> None:
    structures_root = tmp_path / "structures"
    write_candidates(structures_root, "Si", ["Si-001"])
    fake_ap = tmp_path / "ap"
    write_fake_ap(fake_ap)
    config = RelaxationConfig(backend="ase", calculator="ase:mace.calculators:MACECalculator@model", keep=True)

    result = relax_formula("Si", structures_root, config, str(fake_ap))

    assert result.success
    assert (result.run_dir / "Si-001.res").is_file()
    assert (result.run_dir / "Si-001.extxyz").is_file()
    assert (result.run_dir / "Si-001.traj").is_file()
    assert (result.run_dir / ".working" / "inputs" / "Si-001.cell").is_file()


def test_relax_formula_shard_recycles_ap_in_short_chunks(tmp_path: Path) -> None:
    structures_root = tmp_path / "structures"
    write_candidates(structures_root, "Si", ["Si-001", "Si-002", "Si-003"])
    fake_ap = tmp_path / "ap"
    write_fake_ap(fake_ap)
    config = RelaxationConfig(
        backend="symmetrix", calculator="ase:symmetrix:model", shard_size=3, process_chunk_size=2
    )

    result = relax_formula_shard("Si", structures_root, config, 0, 1, 0, 3, str(fake_ap))

    assert result.success
    assert result.output_count == 3
    assert len(list((result.run_dir / "shards" / "0000" / "chunks").glob("*/summary.json"))) == 2
    assert not list(result.run_dir.glob("*.extxyz"))
    assert not list(result.run_dir.glob("*.traj"))


def test_relax_formula_shard_uses_one_structure_chunks_when_configured(tmp_path: Path) -> None:
    structures_root = tmp_path / "structures"
    write_candidates(structures_root, "Si", ["Si-001", "Si-002"])
    fake_ap = tmp_path / "ap"
    write_fake_ap(fake_ap)
    config = RelaxationConfig(
        backend="symmetrix", calculator="ase:symmetrix:model", shard_size=2, process_chunk_size=1
    )

    result = relax_formula_shard("Si", structures_root, config, 0, 1, 0, 2, str(fake_ap))

    assert result.success and result.output_count == 2
    assert len(list((result.run_dir / "shards" / "0000" / "chunks").glob("*/summary.json"))) == 2


def test_relax_formula_detects_missing_output_even_when_ap_returns_zero(tmp_path: Path) -> None:
    structures_root = tmp_path / "structures"
    write_candidates(structures_root, "Si", ["Si-001", "Si-missing"])
    fake_ap = tmp_path / "ap"
    write_fake_ap(fake_ap)
    config = RelaxationConfig(backend="symmetrix", calculator="ase:symmetrix:model")

    result = relax_formula("Si", structures_root, config, str(fake_ap))
    summary = json.loads((result.run_dir / "summary.json").read_text(encoding="utf-8"))

    assert not result.success
    assert result.returncode == 0
    assert result.output_count == 1
    assert summary["status"] == "PARTIAL"
    assert summary["missing_candidate_ids"] == ["Si-missing"]


def test_relax_formula_moves_nonconverged_and_diverged_candidates_to_fail(tmp_path: Path) -> None:
    structures_root = tmp_path / "structures"
    write_candidates(structures_root, "Si", ["Si-001-diverge", "Si-002-false"])
    fake_ap = tmp_path / "ap"
    write_fail_fake_ap(fake_ap)
    config = RelaxationConfig(backend="symmetrix", calculator="ase:symmetrix:model", process_chunk_size=1)

    result = relax_formula_shard("Si", structures_root, config, 0, 1, 0, 2, str(fake_ap))

    fail_dir = result.run_dir / "fail"
    summary = json.loads((result.run_dir / "summary.json").read_text(encoding="utf-8"))
    assert result.success and result.output_count == 0
    assert sorted(path.name for path in fail_dir.glob("*.cell")) == ["Si-001-diverge.cell", "Si-002-false.cell"]
    assert (fail_dir / "Si-002-false.res").is_file()
    assert summary["status"] == "COMPLETE"
    assert summary["failed_count"] == 2
    assert summary["missing_candidate_ids"] == []
    assert not (result.run_dir / "Si-002-false.res").exists()


def test_relax_formula_shards_publish_disjoint_results_and_finalize_once(tmp_path: Path) -> None:
    structures_root = tmp_path / "structures"
    names = [f"Si-{index:03d}" for index in range(5)]
    write_candidates(structures_root, "Si", names)
    fake_ap = tmp_path / "ap"
    write_fake_ap(fake_ap)
    config = RelaxationConfig(
        backend="torch_sim", calculator="torch-sim:mace:model", batch_size=2, shard_size=3
    )

    first = relax_formula_shard("Si", structures_root, config, 0, 2, 0, 3, str(fake_ap))
    first_summary = json.loads((first.run_dir / "summary.json").read_text())
    second = relax_formula_shard("Si", structures_root, config, 1, 2, 3, 5, str(fake_ap))
    summary = json.loads((second.run_dir / "summary.json").read_text())

    assert first.success and first.output_count == 3
    assert first_summary["status"] == "PARTIAL"
    assert second.success and second.output_count == 2
    assert summary["status"] == "COMPLETE"
    assert summary["completed_shard_count"] == 2
    assert summary["output_count"] == 5
    assert (second.run_dir / "packed.res").read_text().splitlines().count("END") == 5
    assert sorted(path.name for path in (second.run_dir / "shards").iterdir() if path.is_dir()) == ["0000", "0001"]


def test_concurrent_relaxation_shards_finalize_without_output_races(tmp_path: Path) -> None:
    structures_root = tmp_path / "structures"
    names = [f"Si-{index:03d}" for index in range(12)]
    write_candidates(structures_root, "Si", names)
    fake_ap = tmp_path / "ap"
    write_fake_ap(fake_ap)
    config = RelaxationConfig(backend="ase", calculator="ase:mace.calculators:MACECalculator@model", shard_size=3)

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [
            executor.submit(relax_formula_shard, "Si", structures_root, config, index, 4, index * 3,
                            (index + 1) * 3, str(fake_ap))
            for index in range(4)
        ]
        results = [future.result() for future in futures]

    summary = json.loads((results[0].run_dir / "summary.json").read_text())
    assert all(result.success and result.output_count == 3 for result in results)
    assert summary["status"] == "COMPLETE"
    assert summary["output_count"] == 12
    assert not list(results[0].run_dir.glob(".*.tmp"))


def test_relax_formula_preserves_partial_results_only_when_retry_is_explicit(tmp_path: Path) -> None:
    structures_root = tmp_path / "structures"
    write_candidates(structures_root, "Si", ["Si-001", "Si-missing"])
    fake_ap = tmp_path / "ap"
    write_fake_ap(fake_ap)
    config = RelaxationConfig(backend="ase", calculator="ase:mace.calculators:MACECalculator@model")
    first = relax_formula("Si", structures_root, config, str(fake_ap))

    with pytest.raises(FileExistsError, match="结果不完整"):
        relax_formula("Si", structures_root, config, str(fake_ap))

    retried = relax_formula("Si", structures_root, config, str(fake_ap), retry_incomplete=True)
    attempts = list((first.run_dir / "attempts").glob("attempt-*"))

    assert not retried.success
    assert retried.run_dir == first.run_dir
    assert len(attempts) == 1
    assert json.loads((attempts[0] / "summary.json").read_text())["status"] == "PARTIAL"
    assert (retried.run_dir / "summary.json").is_file()
    assert not (retried.run_dir / ".working").exists()


def test_relax_formula_resume_runs_only_two_missing_candidates(tmp_path: Path) -> None:
    structures_root = tmp_path / "structures"
    names = [f"Si-{index:03d}" for index in range(1, 6)]
    write_candidates(structures_root, "Si", names)
    fake_ap = tmp_path / "ap"
    calls_path = tmp_path / "calls.log"
    write_resume_fake_ap(fake_ap, calls_path)
    config = RelaxationConfig(backend="ase", calculator="ase:mace.calculators:MACECalculator@model")

    first = relax_formula("Si", structures_root, config, str(fake_ap))
    preserved = {name: (first.run_dir / f"{name}.res").read_bytes() for name in names[:3]}
    second = relax_formula("Si", structures_root, config, str(fake_ap), retry_incomplete=True)
    third = relax_formula("Si", structures_root, config, str(fake_ap))

    calls = calls_path.read_text().splitlines()
    assert not first.success and first.output_count == 3
    assert second.success and second.output_count == 5
    assert third.success and third.skipped
    assert calls == [*(f"1:{name}" for name in names), "2:Si-004", "2:Si-005"]
    assert {name: (second.run_dir / f"{name}.res").read_bytes() for name in names[:3]} == preserved
    assert not (second.run_dir / ".working").exists()
    assert (second.run_dir / "packed.res").read_text().splitlines().count("END") == 5
    resumed_summary = json.loads((second.run_dir / "summary.json").read_text())
    assert resumed_summary["attempt_count"] == 2
    assert resumed_summary["cumulative_elapsed_seconds"] >= resumed_summary["elapsed_seconds"]


def test_sigterm_preserves_three_results_and_resume_runs_two(tmp_path: Path) -> None:
    structures_root = tmp_path / "structures"
    names = [f"Si-{index:03d}" for index in range(1, 6)]
    write_candidates(structures_root, "Si", names)
    fake_ap = tmp_path / "ap"
    marker = tmp_path / "three-complete"
    write_interrupt_fake_ap(fake_ap, marker)
    code = f"""
from pathlib import Path
from airss_benchmark.relaxation import RelaxationConfig, relax_formula
config = RelaxationConfig(backend='ase', calculator='ase:mace.calculators:MACECalculator@model')
result = relax_formula('Si', Path({str(structures_root)!r}), config, {str(fake_ap)!r})
print(result.returncode, result.output_count, result.success)
"""
    process = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 10
    while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
        time.sleep(0.02)
    assert marker.exists(), process.communicate(timeout=1)
    process.send_signal(signal.SIGTERM)
    stdout, stderr = process.communicate(timeout=10)
    assert process.returncode == 0, (stdout, stderr)

    config = RelaxationConfig(backend="ase", calculator="ase:mace.calculators:MACECalculator@model")
    input_files = collect_candidate_cells(structures_root / "Si")
    run_id = create_run_id(config, input_files)
    run_dir = structures_root / "Si" / "relax" / "ase" / run_id
    interrupted = json.loads((run_dir / "summary.json").read_text())
    preserved = {name: (run_dir / f"{name}.res").read_bytes() for name in names[:3]}
    assert interrupted["status"] == "INTERRUPTED"
    assert interrupted["signal"] == "SIGTERM"
    assert interrupted["output_count"] == 3
    assert interrupted["elapsed_seconds"] > 0
    assert interrupted["attempt_count"] == 1

    calls_path = tmp_path / "resume-calls.log"
    calls_path.write_text("prior-attempt\n", encoding="utf-8")
    write_resume_fake_ap(fake_ap, calls_path)
    resumed = relax_formula("Si", structures_root, config, str(fake_ap), retry_incomplete=True)

    assert resumed.success and resumed.output_count == 5
    assert calls_path.read_text().splitlines()[-2:] == ["2:Si-004", "2:Si-005"]
    assert {name: (run_dir / f"{name}.res").read_bytes() for name in names[:3]} == preserved
    resumed_summary = json.loads((run_dir / "summary.json").read_text())
    assert resumed_summary["attempt_count"] == 2
    assert resumed_summary["cumulative_elapsed_seconds"] >= interrupted["elapsed_seconds"]


def test_resume_archives_truncated_result_and_recalculates_it(tmp_path: Path) -> None:
    structures_root = tmp_path / "structures"
    write_candidates(structures_root, "Si", ["Si-001", "Si-002"])
    fake_ap = tmp_path / "ap"
    write_fake_ap(fake_ap)
    config = RelaxationConfig(backend="ase", calculator="ase:mace.calculators:MACECalculator@model")
    inputs = collect_candidate_cells(structures_root / "Si")
    run_id = create_run_id(config, inputs)
    run_dir = structures_root / "Si" / "relax" / "ase" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "Si-001.res").write_text("TITL Si-001 0 1 -1\nCELL 1 1", encoding="utf-8")
    (run_dir / "run.json").write_text(json.dumps({"status": "RUNNING"}), encoding="utf-8")

    resumed = relax_formula("Si", structures_root, config, str(fake_ap), retry_incomplete=True)
    invalid = list((run_dir / "attempts").glob("attempt-*/invalid-results/Si-001.res"))

    assert resumed.success and resumed.output_count == 2
    assert len(invalid) == 1
    assert validate_relaxation_result(run_dir / "Si-001.res", "Si-001")[0]


def test_relax_formulas_preserves_unique_formula_order(tmp_path: Path) -> None:
    structures_root = tmp_path / "structures"
    write_candidates(structures_root, "Si", ["Si-001"])
    write_candidates(structures_root, "Ge", ["Ge-001"])
    fake_ap = tmp_path / "ap"
    write_fake_ap(fake_ap)
    config = RelaxationConfig(backend="ase", calculator="ase:mace.calculators:MACECalculator@model")

    results = relax_formulas(["Si", "Ge", "Si"], structures_root, config, max_workers=2, ap_executable=str(fake_ap))

    assert [result.formula for result in results] == ["Si", "Ge"]
    assert all(result.success for result in results)
