import threading
from pathlib import Path

import pytest

import airss_benchmark.generation.generator as generator_module
from airss_benchmark.generation import GenerationResult, generate_from_csv, read_formulas, save_original_cells


def write_csv(path: Path, rows: list[str]) -> None:
    path.write_text("formula\n" + "\n".join(rows) + "\n", encoding="utf-8")


def write_fake_ap(path: Path) -> None:
    path.write_text(
        """#!/bin/sh
seed=""
formula=""
nmax=""
workdir=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --seed) seed="$2"; shift 2 ;;
        --formula) formula="$2"; shift 2 ;;
        --nmax) nmax="$2"; shift 2 ;;
        --workdir) workdir="$2"; shift 2 ;;
        --build-only) shift ;;
        *) shift ;;
    esac
done
printf '%s|%s|%s\n' "$seed" "$formula" "$nmax" > "$workdir/command.log"
[ "$formula" = "Fail" ] && exit 2
i=1
while [ "$i" -le "$nmax" ]; do
    printf 'generated\n' > "$workdir/$seed-test-$i.cell"
    printf 'original\n' > "$workdir/$seed-test-$i-orig.cell"
    i=$((i + 1))
done
[ "$formula" = "Partial" ] && exit 3
exit 0
""",
        encoding="utf-8",
    )
    path.chmod(0o755)


def test_read_formulas_skips_empty_and_duplicates(tmp_path: Path) -> None:
    csv_path = tmp_path / "formulas.csv"
    write_csv(csv_path, ["Li3PS4", "", "Li7P3S11", "Li3PS4"])

    assert read_formulas(csv_path) == ["Li3PS4", "Li7P3S11"]


def test_read_formulas_requires_formula_column(tmp_path: Path) -> None:
    csv_path = tmp_path / "invalid.csv"
    csv_path.write_text("name\nLi3PS4\n", encoding="utf-8")

    with pytest.raises(ValueError, match="formula"):
        read_formulas(csv_path)


def test_generate_from_csv_uses_formula_seed_and_continues_after_failure(tmp_path: Path) -> None:
    csv_path = tmp_path / "formulas.csv"
    seed_path = tmp_path / "ref_seed.cell"
    fake_ap = tmp_path / "ap"
    output_dir = tmp_path / "airss_structures"
    write_csv(csv_path, ["Li3PS4", "Fail", "Li7P3S11"])
    seed_path.write_text("#NFORM=1\n", encoding="utf-8")
    write_fake_ap(fake_ap)

    results = generate_from_csv(csv_path, seed_path, output_dir, n_structures=2, ap_executable=str(fake_ap))

    assert [result.success for result in results] == [True, False, True]
    assert (output_dir / "Li3PS4" / "Li3PS4.cell").read_text() == "#NFORM=1\n"
    assert (output_dir / "Li3PS4" / "generation" / "command.log").read_text() == "Li3PS4|Li3PS4|2\n"
    assert len(list((output_dir / "Li3PS4" / "generation").glob("Li3PS4-test-*.cell"))) == 2
    assert not list((output_dir / "Li3PS4" / "generation").glob("*-orig.cell"))
    originals = sorted((output_dir / "Li3PS4" / "generation-orig").glob("*-orig.cell"))
    assert len(originals) == 2
    assert all(path.read_text() == "original\n" for path in originals)
    assert (output_dir / "Li7P3S11" / "generation" / "command.log").read_text() == "Li7P3S11|Li7P3S11|2\n"


def test_generate_from_csv_saves_originals_when_ap_fails_after_generation(tmp_path: Path) -> None:
    csv_path = tmp_path / "formulas.csv"
    seed_path = tmp_path / "ref_seed.cell"
    fake_ap = tmp_path / "ap"
    output_dir = tmp_path / "airss_structures"
    write_csv(csv_path, ["Partial"])
    seed_path.write_text("#NFORM=1\n", encoding="utf-8")
    write_fake_ap(fake_ap)

    [result] = generate_from_csv(csv_path, seed_path, output_dir, n_structures=2, ap_executable=str(fake_ap))

    assert not result.success
    assert result.generated_count == 2
    assert not list((output_dir / "Partial" / "generation").glob("*-orig.cell"))
    assert len(list((output_dir / "Partial" / "generation-orig").glob("*-orig.cell"))) == 2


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


def test_generate_from_csv_runs_unique_formulas_in_parallel_and_preserves_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    csv_path = tmp_path / "formulas.csv"
    seed_path = tmp_path / "ref_seed.cell"
    output_dir = tmp_path / "airss_structures"
    formulas = ["Li3PS4", "Li7P3S11", "LiPS3"]
    write_csv(csv_path, [*formulas, "Li3PS4"])
    seed_path.write_text("#NFORM=1\n", encoding="utf-8")
    barrier = threading.Barrier(len(formulas))
    worker_names = set()
    worker_names_lock = threading.Lock()

    def fake_generate_formula(formula, ref_seed_path, output_dir, n_structures, ap_executable):
        with worker_names_lock:
            worker_names.add(threading.current_thread().name)
        barrier.wait(timeout=2)
        generation_dir = output_dir / formula / "generation"
        return GenerationResult(formula, True, generation_dir, n_structures)

    monkeypatch.setattr(generator_module, "generate_formula", fake_generate_formula)

    results = generate_from_csv(csv_path, seed_path, output_dir, n_structures=2, max_workers=3)

    assert [result.formula for result in results] == formulas
    assert len(worker_names) == 3


def test_generate_from_csv_rejects_invalid_max_workers(tmp_path: Path) -> None:
    csv_path = tmp_path / "formulas.csv"
    seed_path = tmp_path / "ref_seed.cell"
    write_csv(csv_path, ["Li3PS4"])
    seed_path.write_text("#NFORM=1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="max_workers"):
        generate_from_csv(csv_path, seed_path, tmp_path / "output", n_structures=1, max_workers=0)
