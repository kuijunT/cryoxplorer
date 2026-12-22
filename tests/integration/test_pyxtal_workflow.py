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


@pytest.mark.parametrize(
    "formula,group,units,overrides,atoms",
    [
        ("NaCl", 225, 4, {"sites": {"Na": [{"wyckoff": "4a"}], "Cl": [{"wyckoff": "4b"}]}}, 8),
        ("NaCl", 225, 4, {"sites": {"Na": [{"wyckoff": "4a", "coords": [0, 0, 0]}]}}, 8),
        ("NaCl", 225, 1, {"conventional": False}, 8),
        ("NaCl", 225, 4, {"rocksalt": True}, 8),
        ("Si", 227, 8, {}, 8),
        ("Mg", 194, 2, {"hall_number": 488, "use_asu": True, "sites": {"Mg": [{"wyckoff": "2c"}]}}, 2),
        (
            "Bi",
            166,
            2,
            {
                "hall_number": 459,
                "sites": {"Bi": [{"wyckoff": "2c", "coords": [0.234] * 3}]},
                "lattice": dict(a=4.75, b=4.75, c=4.75, alpha=57.23, beta=57.23, gamma=57.23),
            },
            2,
        ),
        (
            "NaCl",
            3,
            2,
            {
                "hall_number": 4,
                "sites": {"Na": [{"wyckoff": "2e", "coords": [0.24, 0.36, 0.71]}]},
                "lattice": dict(a=6, b=7, c=5, alpha=90, beta=90, gamma=103),
            },
            4,
        ),
        ("NaCl", 68, 16, {"hall_number": 324, "use_asu": True}, 32),
    ],
    ids=["occupied", "partial", "primitive", "fixed", "diamond", "hexagonal", "rhombohedral", "unique_c", "origin"],
)
def test_3d_crystal_constraints_cli(tmp_path, formula, group, units, overrides, atoms):
    """Exercise the published three-dimensional controls through CLI, freeze and resume."""
    from ase.io import read
    from pymatgen.io.ase import AseAtomsAdaptor
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

    root, output = tmp_path / "run", tmp_path / "cells"
    if "rocksalt" in overrides:
        config = Path(__file__).resolve().parents[2] / "examples/generators/pyxtal-rocksalt.yaml"
    else:
        config = tmp_path / "generator.yaml"
        data = {"space_group": group, "formula_units": units, "seed": 2718, **overrides}
        config.write_text(yaml.safe_dump(data))
    args = [
        "run",
        "--generator",
        "pyxtal",
        "--generator-config",
        str(config),
        "--formula",
        formula,
        "--num-structures",
        "2",
        "--workers",
        "1",
        "--no-progress",
        "--run-dir",
        str(root),
        "--output-dir",
        str(output),
    ]
    assert cli.main(args) == 0
    rows = records.candidate_records(root / formula)
    assert len(rows) == 2
    cells = sorted((output / formula / "generation").glob("*.cell"))
    assert len(cells) == 2
    for path in cells:
        cell = read(path, calculator_args={"keyword_tolerance": 3})
        assert len(cell) == atoms and np.isfinite(cell.positions).all()
        assert np.isfinite(cell.cell.array).all() and cell.get_volume() > 0
        structure = AseAtomsAdaptor.get_structure(cell)
        assert SpacegroupAnalyzer(structure, symprec=0.01).get_space_group_number() == group
        if "lattice" in overrides:
            assert np.allclose(cell.cell.cellpar(), list(overrides["lattice"].values()), atol=1e-6, rtol=0)
            for symbol, sites in overrides["sites"].items():
                coords = structure.frac_coords[list(structure.indices_from_symbol(symbol))]
                delta = coords - sites[0]["coords"]
                assert np.any(np.all(np.abs(delta - np.rint(delta)) < 1e-7, axis=1))
        if formula == "NaCl":
            assert structure.composition.get_el_amt_dict() == {"Na": atoms // 2, "Cl": atoms // 2}
            if "rocksalt" in overrides:
                assert np.allclose(cell.cell.cellpar(), [5.64] * 3 + [90] * 3)
                assert np.min(structure.distance_matrix[np.triu_indices(8, 1)]) == pytest.approx(2.82)
        else:
            assert structure.composition.get_el_amt_dict() == {formula: atoms}
    before = records.digest(root / formula / "generation.log")
    assert cli.main(["status", str(root), "--json"]) == 0
    assert cli.main(["resume", str(root), "--no-progress"]) == 0
    assert records.digest(root / formula / "generation.log") == before
    assert records.candidate_records(root / formula) == rows


def test_all_hall_bases_against_spglib():
    """Check general multiplicities, rotations and origins in all 530 settings independently."""
    import spglib

    from cryoxplorer.generation.crystal_controls import _group, symmetry_options

    def operation(rotation, shift):
        # Hall translations are rational multiples of 1/24, modulo lattice translations.
        assert np.allclose(rotation, np.rint(rotation))
        assert np.allclose(24 * shift, np.rint(24 * shift))
        return (*np.rint(rotation).astype(int).flat, *np.rint(24 * shift).astype(int) % 24)

    seen = set()
    for number in range(1, 231):
        options = symmetry_options(number)
        for item in options["halls"]:
            hall = item["number"]
            group, basis, _ = _group(number, hall)
            assert spglib.get_spacegroup_type(hall).number == number
            native = spglib.get_symmetry_from_database(hall)
            reference = {operation(r, t) for r, t in zip(native["rotations"], native["translations"], strict=True)}
            p = basis.matrix.T
            actual = set()
            for op in group[0].ops:
                rotation = np.linalg.solve(p, op.rotation_matrix @ p)
                shift = np.linalg.solve(p, op.operate(basis.origin) - basis.origin)
                actual.add(operation(rotation, shift))
            assert actual == reference, hall
            assert len(group[0]) == len(reference) * basis.index
            assert all(wp.multiplicity % basis.index == 0 for wp in group)
            seen.add(hall)
    assert seen == set(range(1, 531))


def test_all_wyckoff_representatives_round_trip():
    """All 3,467 displayed representatives must work as fractional inputs in their own basis."""
    from pymatgen.core.operations import SymmOp

    from cryoxplorer.generation.crystal_controls import _group, _sites, symmetry_options

    # Keep free parameters away from higher-symmetry special positions.
    point = np.array([0.13242127, 0.275632345, 0.34718138])
    checked = 0
    for number in range(1, 231):
        for choice in symmetry_options(number)["halls"]:
            hall = choice["number"]
            group, basis, _ = _group(number, hall)
            options = symmetry_options(number, hall)
            for wp, site in zip(group, options["sites"], strict=True):
                representative = SymmOp.from_xyz_str(site["representative"])
                coords = representative.operate(point) % 1
                requested = {"Si": [{"wyckoff": site["label"], "coords": coords.tolist()}]}
                rows = _sites(requested, {"Si": site["multiplicity"] * basis.index}, group, basis)
                assert rows[0][0][0] == wp.get_label(), (number, hall, site)
                checked += 1
    assert checked == 3467
