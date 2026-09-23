from pathlib import Path

import pytest

from airss_benchmark.generation import generate_formula, save_original_cells
from airss_benchmark.generation.generator import _generation_environment


def write_fake_ap(path: Path) -> None:
    path.write_text(
        """#!/bin/sh
seed=""
formula=""
nmax=""
workdir=""
walltime_buffer=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --seed) seed="$2"; shift 2 ;;
        --formula) formula="$2"; shift 2 ;;
        --nmax) nmax="$2"; shift 2 ;;
        --workdir) workdir="$2"; shift 2 ;;
        --walltime-buffer) walltime_buffer="$2"; shift 2 ;;
        --build-only) shift ;;
        *) shift ;;
    esac
done
printf '%s|%s|%s|%s\n' "$seed" "$formula" "$nmax" "$walltime_buffer" > "$workdir/command.log"
[ "$formula" = "Fail" ] || [ "$seed" = "Fail" ] && exit 2
i=1
while [ "$i" -le "$nmax" ]; do
    printf 'generated\n' > "$workdir/$seed-test-$i.cell"
    printf 'original\n' > "$workdir/$seed-test-$i-orig.cell"
    i=$((i + 1))
done
[ "$formula" = "Partial" ] || [ "$seed" = "Partial" ] && exit 3
exit 0
""",
        encoding="utf-8",
    )
    path.chmod(0o755)


def test_generate_formula_uses_formula_seed_and_saves_originals(tmp_path: Path) -> None:
    seed_path = tmp_path / "ref_seed.cell"
    fake_ap = tmp_path / "ap"
    output_dir = tmp_path / "airss_structures"
    seed_path.write_text("#NFORM=1\n", encoding="utf-8")
    write_fake_ap(fake_ap)

    result = generate_formula("Li3PS4", seed_path, output_dir, n_structures=2, ap_executable=str(fake_ap))

    assert result.success
    assert (output_dir / "Li3PS4" / "Li3PS4.cell").read_text() == "#FORMULA=Li3PS4\n#NFORM=1\n"
    assert (output_dir / "Li3PS4" / "generation" / "command.log").read_text() == "Li3PS4||2|0\n"
    assert len(list((output_dir / "Li3PS4" / "generation").glob("Li3PS4-test-*.cell"))) == 2
    assert not list((output_dir / "Li3PS4" / "generation").glob("*-orig.cell"))
    originals = sorted((output_dir / "Li3PS4" / "generation-orig").glob("*-orig.cell"))
    assert len(originals) == 2
    assert all(path.read_text() == "original\n" for path in originals)


def test_generate_formula_saves_originals_when_ap_fails_after_generation(tmp_path: Path) -> None:
    seed_path = tmp_path / "ref_seed.cell"
    fake_ap = tmp_path / "ap"
    output_dir = tmp_path / "airss_structures"
    seed_path.write_text("#NFORM=1\n", encoding="utf-8")
    write_fake_ap(fake_ap)

    result = generate_formula("Partial", seed_path, output_dir, n_structures=2, ap_executable=str(fake_ap))

    assert not result.success
    assert result.generated_count == 2
    assert not list((output_dir / "Partial" / "generation").glob("*-orig.cell"))
    assert len(list((output_dir / "Partial" / "generation-orig").glob("*-orig.cell"))) == 2


def test_generate_formula_rejects_empty_cells(tmp_path: Path) -> None:
    seed_path = tmp_path / "ref_seed.cell"
    fake_ap = tmp_path / "ap"
    output_dir = tmp_path / "airss_structures"
    seed_path.write_text("#NFORM=1\n", encoding="utf-8")
    write_fake_ap(fake_ap)
    fake_ap.write_text(fake_ap.read_text(encoding="utf-8").replace("generated\n", ""), encoding="utf-8")

    result = generate_formula("Li3PS4", seed_path, output_dir, n_structures=2, ap_executable=str(fake_ap))

    assert not result.success
    assert result.generated_count == 0


def test_generation_environment_uses_exact_slurm_array_element(monkeypatch) -> None:
    monkeypatch.setenv("SLURM_JOB_ID", "547874")
    monkeypatch.setenv("SLURM_ARRAY_JOB_ID", "547874")
    monkeypatch.setenv("SLURM_ARRAY_TASK_ID", "2")

    environment = _generation_environment()

    assert environment["SLURM_JOB_ID"] == "547874_2"


def test_save_original_cells_rejects_different_existing_content(tmp_path: Path) -> None:
    generation_dir = tmp_path / "generation"
    original_dir = tmp_path / "generation-orig"
    generation_dir.mkdir()
    original_dir.mkdir()
    (generation_dir / "Li-test-orig.cell").write_text("new\n", encoding="utf-8")
    destination = original_dir / "Li-test-orig.cell"
    destination.write_text("existing\n", encoding="utf-8")

    with pytest.raises(FileExistsError, match="内容不同"):
        save_original_cells(generation_dir, original_dir)

    assert (generation_dir / "Li-test-orig.cell").read_text() == "new\n"
    assert destination.read_text() == "existing\n"
