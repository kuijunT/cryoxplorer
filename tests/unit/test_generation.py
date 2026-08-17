from pathlib import Path

import pytest

from airss_benchmark.generation import generate_from_csv, read_formulas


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
    assert (output_dir / "Li7P3S11" / "generation" / "command.log").read_text() == "Li7P3S11|Li7P3S11|2\n"
