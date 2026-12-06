"""Explicit real PyXtal CPU generation and optional native AP; disposable directories only."""

import json
import os
from pathlib import Path

import numpy as np
import pytest
import yaml

from cryoxplorer import cli, records

pytestmark = pytest.mark.skipif(
    os.environ.get("CRYOX_RUN_PYXTAL_INTEGRATION") != "1", reason="Requires explicit real PyXtal CPU opt-in"
)


def write_config(tmp_path, units=4):
    filename = tmp_path / "pyxtal.yaml"
    filename.write_text(
        yaml.safe_dump(
            {
                "space_group": 225,
                "formula_units": units,
                "seed": 2718,
                "max_count": 10,
                "runtime": {"omp_threads": 1, "mkl_threads": 1},
            }
        )
    )
    return filename


def test_native_pyxtal_reproducibility_cell_and_negative_composition(tmp_path):
    from ase.io import read
    from pymatgen.io.ase import AseAtomsAdaptor
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

    from cryoxplorer.config.generators import load_generator_config
    from cryoxplorer.generation.pyxtal import prepare

    config = load_generator_config("pyxtal", write_config(tmp_path))
    left = prepare("NaCl", None, tmp_path / "left", config, 3)
    right = prepare("NaCl", None, tmp_path / "right", config, 3)
    assert left["generated_count"] == right["generated_count"] == 3
    summary = []
    for first, second in zip(left["cells"], right["cells"]):
        a = read(first, calculator_args={"keyword_tolerance": 3})
        b = read(second, calculator_args={"keyword_tolerance": 3})
        structure = AseAtomsAdaptor.get_structure(a)
        assert structure.composition.get_el_amt_dict() == {"Na": 4, "Cl": 4}
        group = SpacegroupAnalyzer(structure, symprec=0.01, angle_tolerance=5).get_space_group_number()
        assert group == 225 and len(a) == 8
        assert np.allclose(a.cell.array, b.cell.array, rtol=0, atol=1e-8)
        assert np.allclose(a.get_scaled_positions(), b.get_scaled_positions(), rtol=0, atol=1e-8)
        summary.append(
            {
                "cell": str(first),
                "atoms": 8,
                "space_group": group,
                "volume": structure.volume,
                "sha256": records.digest(first),
            }
        )
    (tmp_path / "verification.json").write_text(json.dumps(summary, indent=2))
    with pytest.raises(ValueError, match="incompatible composition"):
        prepare("NaCl", None, tmp_path / "negative", {**config, "formula_units": 1})


def test_native_pyxtal_cli_generate_status_and_resume(tmp_path, capsys):
    config = write_config(tmp_path)
    root, output = tmp_path / "run", tmp_path / "structures"
    assert (
        cli.main(
            [
                "run",
                "--generator",
                "pyxtal",
                "--generator-config",
                str(config),
                "--formula",
                "NaCl",
                "--num-structures",
                "3",
                "--workers",
                "1",
                "--no-progress",
                "--run-dir",
                str(root),
                "--output-dir",
                str(output),
            ]
        )
        == 0
    )
    rows = records.candidate_records(root / "NaCl")
    assert len(rows) == 3 and {row["status"] for row in rows} == {"GENERATED"}
    assert len(list((output / "NaCl/generation").glob("*.cell"))) == 3
    log = root / "NaCl/generation.log"
    before = log.read_bytes()
    assert before.count(b'"event": "ap_start"') == 1
    assert cli.main(["status", str(root), "--json"]) == 0
    capsys.readouterr()
    assert cli.main(["resume", str(root), "--no-progress"]) == 0
    assert log.read_bytes() == before
    assert len(records.candidate_records(root / "NaCl")) == 3


def test_native_pyxtal_task_keeps_unreduced_formula(tmp_path):
    write_config(tmp_path, units=1)
    task = tmp_path / "task.yaml"
    task.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "generator": "pyxtal",
                "generator_config": "pyxtal.yaml",
                "tasks": [{"task_id": "nacl-eight", "generation_mode": "formula", "conditions": {"formula": "Na4Cl4"}}],
            }
        )
    )
    root, output = tmp_path / "run", tmp_path / "structures"
    assert (
        cli.main(
            ["run", "--task-config", str(task), "--no-progress", "--run-dir", str(root), "--output-dir", str(output)]
        )
        == 0
    )
    rows = records.candidate_records(root / "nacl-eight")
    assert len(rows) == 1 and rows[0]["status"] == "GENERATED"
    assert rows[0]["composition"] == {"Cl": 4, "Na": 4} and rows[0]["atom_count"] == 8
    assert records.read_run(root)["spec"]["tasks"]["nacl-eight"]["conditions"] == {"formula": "Na4Cl4"}
    assert len(list((output / "tasks/nacl-eight/generation").glob("*.cell"))) == 1


@pytest.mark.skipif(os.environ.get("CRYOX_RUN_AP_INTEGRATION") != "1", reason="Requires real AP/model opt-in")
def test_native_pyxtal_generation_and_ap_relaxation(tmp_path):
    from cryoxplorer.relaxation.config import DEFAULT_MODEL_PATH

    assert DEFAULT_MODEL_PATH.is_file(), "Prepare the local relaxation model before native validation"
    executable = Path(os.environ.get("CRYOX_AP", Path(os.sys.executable).parent / "ap"))
    assert executable.is_file(), "Prepare AP before native validation"
    config = write_config(tmp_path)
    root, output = tmp_path / "run", tmp_path / "structures"
    assert (
        cli.main(
            [
                "run",
                "--generator",
                "pyxtal",
                "--generator-config",
                str(config),
                "--formula",
                "NaCl",
                "--num-structures",
                "1",
                "--backend",
                "symmetrix",
                "--model",
                str(DEFAULT_MODEL_PATH),
                "--fmax",
                "0.1",
                "--max-iterations",
                "200",
                "--candidate-timeout",
                "180",
                "--workers",
                "1",
                "--omp-threads",
                "1",
                "--mkl-threads",
                "1",
                "--ap-executable",
                str(executable),
                "--no-progress",
                "--run-dir",
                str(root),
                "--output-dir",
                str(output),
            ]
        )
        == 0
    )
    rows = records.candidate_records(root / "NaCl")
    assert len(rows) == 1 and rows[0]["status"] in {"CONVERGED", "NONCONVERGED"}
    assert rows[0]["atom_count"] == 8
    assert records.artifact_path(root / "NaCl", rows[0]["input_path"]).is_file()
    result = records.artifact_path(root / "NaCl", rows[0]["result_path"])
    assert result.is_file() and records.digest(result) == rows[0]["result_sha256"]
    from cryoxplorer.evaluation.matching import load_structure

    assert load_structure(result).composition.get_el_amt_dict() == {"Na": 4, "Cl": 4}
    (tmp_path / "verification.json").write_text(json.dumps(rows, indent=2))
