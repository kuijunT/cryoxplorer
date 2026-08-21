from pathlib import Path

from airss_benchmark.generation.cli import main


def write_fake_ap(path: Path) -> None:
    path.write_text(
        """#!/bin/sh
formula=""
nmax=""
workdir=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --formula) formula="$2"; shift 2 ;;
        --nmax) nmax="$2"; shift 2 ;;
        --workdir) workdir="$2"; shift 2 ;;
        *) shift ;;
    esac
done
i=1
while [ "$i" -le "$nmax" ]; do
    printf 'generated\n' > "$workdir/$formula-test-$i.cell"
    printf 'original\n' > "$workdir/$formula-test-$i-orig.cell"
    i=$((i + 1))
done
exit 0
""",
        encoding="utf-8",
    )
    path.chmod(0o755)


def test_generation_cli_generates_target_and_saves_originals(tmp_path: Path) -> None:
    seed_cell = tmp_path / "seed.cell"
    output_dir = tmp_path / "structures"
    fake_ap = tmp_path / "ap"
    seed_cell.write_text("#NFORM=1\n", encoding="utf-8")
    write_fake_ap(fake_ap)

    returncode = main(
        [
            "--formula", "Si", "--count", "2", "--seed-cell", str(seed_cell),
            "--output-dir", str(output_dir), "--ap-executable", str(fake_ap)
        ]
    )

    assert returncode == 0
    assert len(list((output_dir / "Si" / "generation").glob("Si-test-*.cell"))) == 2
    assert not list((output_dir / "Si" / "generation").glob("*-orig.cell"))
    assert len(list((output_dir / "Si" / "generation-orig").glob("*-orig.cell"))) == 2


def test_generation_cli_skips_complete_existing_library(tmp_path: Path, capsys) -> None:
    generation_dir = tmp_path / "structures" / "Si" / "generation"
    generation_dir.mkdir(parents=True)
    for index in range(2):
        (generation_dir / f"Si-existing-{index}.cell").write_text("existing\n", encoding="utf-8")

    returncode = main(
        ["--formula", "Si", "--count", "2", "--output-dir", str(tmp_path / "structures")]
    )

    assert returncode == 0
    assert "跳过生成" in capsys.readouterr().out


def test_generation_cli_rejects_partial_existing_library(tmp_path: Path, capsys) -> None:
    generation_dir = tmp_path / "structures" / "Si" / "generation"
    generation_dir.mkdir(parents=True)
    (generation_dir / "Si-existing.cell").write_text("existing\n", encoding="utf-8")

    returncode = main(
        ["--formula", "Si", "--count", "2", "--output-dir", str(tmp_path / "structures")]
    )

    assert returncode == 1
    assert "不会自动追加" in capsys.readouterr().err
