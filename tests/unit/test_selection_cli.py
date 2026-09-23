from pathlib import Path

import pytest

import airss_benchmark.evaluation.selection_cli as cli_module
from airss_benchmark.evaluation.selection import RankedStructure


def ranked(candidate_id: str, enthalpy: float, atom_count: int, root: Path) -> RankedStructure:
    return RankedStructure(
        candidate_id=candidate_id, result_path=root / f"{candidate_id}.res", enthalpy_ev=enthalpy,
        atom_count=atom_count
    )


def test_cli_writes_ranked_csv_to_stdout(monkeypatch, tmp_path: Path, capsys) -> None:
    captured = {}

    def fake_select(formula, n, structures_root, backend, run_id):
        captured.update({
            "formula": formula, "n": n, "structures_root": structures_root,
            "backend": backend, "run_id": run_id,
        })
        return [ranked("DyCu-002", -10.0, 2, tmp_path), ranked("DyCu-001", -9.0, 2, tmp_path)]

    monkeypatch.setattr(cli_module, "select_lowest_energy_structures", fake_select)

    returncode = cli_module.main([
        "--formula", "DyCu", "--top-n", "2", "--structures-root", str(tmp_path),
        "--backend", "symmetrix", "--run-id", "run-a",
    ])

    output = capsys.readouterr().out
    assert returncode == 0
    assert captured == {
        "formula": "DyCu", "n": 2, "structures_root": tmp_path,
        "backend": "symmetrix", "run_id": "run-a",
    }
    assert output.splitlines()[0] == ",".join(cli_module.FIELDS)
    assert output.splitlines()[1].startswith("1,DyCu-002,")
    assert output.splitlines()[2].startswith("2,DyCu-001,")


def test_cli_writes_csv_file_and_summary(monkeypatch, tmp_path: Path, capsys) -> None:
    monkeypatch.setattr(
        cli_module, "select_lowest_energy_structures",
        lambda *args, **kwargs: [ranked("Si-001", -5.0, 1, tmp_path)],
    )
    output_path = tmp_path / "reports" / "selected.csv"

    returncode = cli_module.main(["--formula", "Si", "--output", str(output_path)])

    assert returncode == 0
    assert output_path.read_text(encoding="utf-8").splitlines()[1].startswith("1,Si-001,")
    assert str(output_path) in capsys.readouterr().out


def test_cli_reports_selection_error(monkeypatch, capsys) -> None:
    def fail(*args, **kwargs):
        raise ValueError("有效收敛结果不足")

    monkeypatch.setattr(cli_module, "select_lowest_energy_structures", fail)

    assert cli_module.main(["--formula", "Si", "--top-n", "2"]) == 1
    assert "error: 有效收敛结果不足" in capsys.readouterr().err


def test_cli_copies_selected_structures(monkeypatch, tmp_path: Path, capsys) -> None:
    selected = [ranked("Si-001", -5.0, 1, tmp_path)]
    destination = tmp_path / "copied"
    captured = {}
    monkeypatch.setattr(cli_module, "select_lowest_energy_structures", lambda *args, **kwargs: selected)

    def fake_copy(items, target):
        captured["items"] = items
        captured["target"] = target
        return [target / "Si-001.res"]

    monkeypatch.setattr(cli_module, "copy_selected_structures", fake_copy)

    assert cli_module.main(["--formula", "Si", "--cp", str(destination)]) == 0
    streams = capsys.readouterr()
    assert captured == {"items": selected, "target": destination}
    assert streams.out.splitlines()[0] == ",".join(cli_module.FIELDS)
    assert "已复制 1 个结构" in streams.err


def test_help_describes_directory_and_run_selection(capsys) -> None:
    with pytest.raises(SystemExit) as error:
        cli_module.parse_args(["--help"])

    help_text = capsys.readouterr().out
    assert error.value.code == 0
    assert "STRUCTURES_ROOT/FORMULA/relax/BACKEND/RUN_ID" in help_text
    assert "--run-id" in help_text
    assert "--output" in help_text
    assert "--cp" in help_text
