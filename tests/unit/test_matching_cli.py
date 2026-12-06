from pathlib import Path

import pytest

import cryoxplorer.evaluation.matching_cli as cli_module


def test_cli_uses_path_arguments_and_writes_report(monkeypatch, tmp_path: Path, capsys) -> None:
    captured = {}
    benchmark_path = tmp_path / "benchmark.csv"
    structures_root = tmp_path / "structures"
    output_path = tmp_path / "report.csv"

    def fake_match(csv_path, run, n, config, stage):
        captured.update(
            {
                "csv_path": csv_path,
                "run": run,
                "n": n,
                "config": config,
                "stage": stage,
            }
        )
        return []

    monkeypatch.setattr(cli_module, "match_benchmark_csv", fake_match)
    monkeypatch.setattr(cli_module, "write_match_csv", lambda results, path: path.resolve())

    returncode = cli_module.main(
        [
            "--csv",
            str(benchmark_path),
            "--run",
            str(structures_root),
            "--output",
            str(output_path),
            "--top-n",
            "3",
        ]
    )

    assert returncode == 0
    assert captured["csv_path"] == benchmark_path
    assert captured["run"] == structures_root
    assert captured["n"] == 3
    assert str(output_path) in capsys.readouterr().out


def test_cli_reports_domain_error_without_traceback(monkeypatch, tmp_path: Path, capsys) -> None:
    def fail(*args, **kwargs):
        raise ValueError("benchmark CSV 没有数据行")

    monkeypatch.setattr(cli_module, "match_benchmark_csv", fail)

    returncode = cli_module.main(
        ["--run", str(tmp_path), "--csv", str(tmp_path / "benchmark.csv"), "--output", str(tmp_path / "out.csv")]
    )

    captured = capsys.readouterr()
    assert returncode == 1
    assert "error: benchmark CSV 没有数据行" in captured.err
    assert "Traceback" not in captured.err


def test_cli_copies_structures_only_when_requested(monkeypatch, tmp_path: Path) -> None:
    output_path = tmp_path / "report.csv"
    saved_dirs = []

    monkeypatch.setattr(cli_module, "match_benchmark_csv", lambda **kwargs: [])
    monkeypatch.setattr(cli_module, "write_match_csv", lambda results, path: path)
    monkeypatch.setattr(
        cli_module,
        "save_matched_structures",
        lambda results, path: saved_dirs.append(path) or results,
    )

    assert (
        cli_module.main(
            ["--run", str(tmp_path), "--csv", str(tmp_path / "benchmark.csv"), "--output", str(output_path)]
        )
        == 0
    )
    assert saved_dirs == []

    custom_dir = tmp_path / "matched"
    saved_dirs.clear()
    assert (
        cli_module.main(
            [
                "--run",
                str(tmp_path),
                "--csv",
                str(tmp_path / "benchmark.csv"),
                "--output",
                str(output_path),
                "--structures-output-dir",
                str(custom_dir),
            ]
        )
        == 0
    )
    assert saved_dirs == [custom_dir]


@pytest.mark.parametrize("flag", ["--save-structures", "--no-save-structures"])
def test_cli_rejects_removed_save_flags(flag, tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as error:
        cli_module.parse_args(
            [
                "--run",
                str(tmp_path),
                "--csv",
                str(tmp_path / "benchmark.csv"),
                "--output",
                str(tmp_path / "report.csv"),
                flag,
            ]
        )
    assert error.value.code == 2
