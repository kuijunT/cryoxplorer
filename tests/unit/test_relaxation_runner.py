import json
import os
from pathlib import Path

import pytest

from airss_benchmark.relaxation import (
    RelaxationConfig,
    build_ap_relax_command,
    build_relaxation_environment,
    collect_candidate_cells,
    create_run_id,
    relax_formula,
    relax_formulas,
)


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
        *) printf 'result %s\n' "$name" > "$workdir/$name.res" ;;
    esac
done
[ "$pack" -eq 1 ] && printf 'packed\n' > "$workdir/packed.res"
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
        printf 'result %s\n' "$name" > "$workdir/$name.res"
    elif [ "$name" != "Si-004" ] && [ "$name" != "Si-005" ]; then
        printf 'result %s\n' "$name" > "$workdir/$name.res"
    fi
done
exit 0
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
    assert environment["AIRSSPY_SYMMETRIX_CACHE"].endswith("/cache")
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
    assert len(list((result.run_dir / "inputs").glob("*.cell"))) == 2
    assert (formula_dir / "generation" / "Si-001.cell").read_text() == "structure Si-001\n"
    assert (result.run_dir / "packed.res").is_file()
    run_record = json.loads((result.run_dir / "run.json").read_text(encoding="utf-8"))
    summary = json.loads((result.run_dir / "summary.json").read_text(encoding="utf-8"))
    assert run_record["environment"]["ap_version"] == "fake-ap 1.0"
    assert summary["status"] == "COMPLETE"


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
    assert [path.name for path in (retried.run_dir / "inputs").glob("*.cell")] == ["Si-missing.cell"]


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
    assert sorted(path.name for path in (second.run_dir / "inputs").glob("*.cell")) == ["Si-004.cell", "Si-005.cell"]
    assert len((second.run_dir / "packed.res").read_text().splitlines()) == 5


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
