from pathlib import Path

from cryoxplorer.datasets import dataset_cli


def test_dataset_cli_build_dispatches_to_builder(monkeypatch, tmp_path: Path, capsys) -> None:
    captured = {}

    def fake_build(input_csv, output_dir, **kwargs):
        captured.update({"input_csv": input_csv, "output_dir": output_dir, **kwargs})
        return tmp_path / "dataset.csv"

    monkeypatch.setattr(dataset_cli, "build_dataset", fake_build)

    assert (
        dataset_cli.main(
            [
                "build",
                str(tmp_path / "input.csv"),
                "--output-dir",
                str(tmp_path / "dataset"),
                "--from-mp",
            ]
        )
        == 0
    )
    assert captured["input_csv"] == tmp_path / "input.csv"
    assert captured["output_dir"] == tmp_path / "dataset"
    assert captured["from_mp"] is True
    assert "标准 dataset" in capsys.readouterr().out


def test_benchmark_cli_without_levels_uses_auto_builder_for_all_sources(monkeypatch, tmp_path: Path) -> None:
    from cryoxplorer.datasets import cli as benchmark_cli

    input_path = tmp_path / "input.csv"
    input_path.write_text("formula\nSi\n", encoding="utf-8")
    captured = []

    monkeypatch.setenv("MP_API_KEY", "test-key")
    monkeypatch.setattr(benchmark_cli, "fetch_from_mp", lambda **kwargs: "mp-data")
    monkeypatch.setattr(benchmark_cli, "read_from_csv", lambda *args, **kwargs: "csv-data")
    monkeypatch.setattr(
        benchmark_cli,
        "build_balanced_levels",
        lambda dataframe, **kwargs: captured.append(dataframe),
    )

    assert benchmark_cli.main(["--source", "mp"]) == 0
    assert benchmark_cli.main(["--source", "csv", "--input", str(input_path)]) == 0
    assert captured == ["mp-data", "csv-data"]
