"""Nested PyXtal controls, crystallographic preflight, and periodic constraints."""

from pathlib import Path

import pytest
import yaml

from cryoxplorer.generation import crystal_controls as crystal
from cryoxplorer.generation import pyxtal
from cryoxplorer.generation.parameters import CRYSTAL, validate_parameters

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/generators/pyxtal-rocksalt.yaml"
ROCKSALT = yaml.safe_load(EXAMPLE.read_text())
LATTICE = ROCKSALT["lattice"]
PAIR = ROCKSALT["element_pairs"][0]


def settings(**updates):
    """Use defaults with one NaCl conventional cell."""
    pytest.importorskip("pyxtal")
    return pyxtal.normalize_config({"space_group": 225, "formula_units": 4, "seed": 7, **updates}, EXAMPLE, {})


@pytest.mark.parametrize(
    "key,value",
    [
        ("hall_number", False),
        ("hall_number", 531),
        ("conventional", 0),
        ("use_asu", 1),
        ("lattice", [1] * 6),
        ("lattice", {"a": 1}),
        ("lattice", {**LATTICE, "b": True}),
        ("lattice", {**LATTICE, "c": float("inf")}),
        ("lattice", {**LATTICE, "beta": 180}),
        ("sites", []),
        ("sites", {"Xx": [{"wyckoff": "4b"}]}),
        ("sites", {"Na": []}),
        ("sites", {"Cl": [{"wyckoff": "b"}]}),
        ("sites", {"Cl": [{"wyckoff": "4a", "tag": 1}]}),
        ("sites", {"Cl": [{"wyckoff": "4a", "coords": [1, 2]}]}),
        ("sites", {"Cl": [{"wyckoff": "4a", "coords": [0, float("nan"), 1]}]}),
        ("element_pairs", []),
        ("element_pairs", [PAIR | {"distance": False}]),
        ("element_pairs", [PAIR | {"distance": -1}]),
        ("element_pairs", [PAIR | {"elements": ["Na"]}]),
        ("element_pairs", [PAIR, PAIR | {"elements": ["Cl", "Na"]}]),
    ],
)
def test_malformed_controls(key, value):
    with pytest.raises(ValueError, match=key):
        validate_parameters({key: value}, CRYSTAL)


@pytest.mark.parametrize(
    "updates,error",
    [
        ({"lattice": LATTICE, "factor": 1.1}, "factor"),
        ({"lattice": LATTICE | {"c": 3.0}}, "incompatible"),
        ({"lattice": LATTICE | {"alpha": 130, "beta": 130, "gamma": 100}}, "impossible"),
        ({"lattice": LATTICE | {"beta": 20, "gamma": 20}}, "impossible"),
        ({"hall_number": 488}, "does not belong"),
        ({"element_pairs": [{"elements": ["Na", "K"], "distance": 1.0}]}, "absent"),
        ({"sites": {"K": [{"wyckoff": "4a"}]}}, "absent"),
        ({"sites": {"Na": [{"wyckoff": "4c"}]}}, "Invalid"),
        ({"sites": {"Na": [{"wyckoff": "8c"}]}}, "exceed"),
        ({"sites": {"Na": [{"wyckoff": "4a"}], "Cl": [{"wyckoff": "4a"}]}}, "occupied"),
        ({"sites": {"Na": [{"wyckoff": "4a", "coords": [0.5] * 3}]}}, "representative"),
        ({"sites": {"Na": [{"wyckoff": "4a"}]}, "formula_units": 5}, "Remaining"),
        ({"space_group": 2, "sites": {"Na": [{"wyckoff": "2i", "coords": [0] * 3}]}}, "reduce"),
        (
            {
                "space_group": 2,
                "sites": {
                    "Na": [{"wyckoff": "2i", "coords": [0.1] * 3}],
                    "Cl": [{"wyckoff": "2i", "coords": [0.9] * 3}],
                },
            },
            "overlap",
        ),
    ],
)
def test_incompatible_crystal_constraints(updates, error):
    pytest.importorskip("pyxtal")
    with pytest.raises(ValueError, match=error):
        pyxtal.normalize_conditions("formula", {"formula": "NaCl"}, settings(**updates))


def test_setting_specific_representatives():
    pytest.importorskip("pyxtal")
    options = crystal.symmetry_options(225)
    assert options["default_hall"] == options["hall_number"] == 523
    assert options["cell_multiplier"] == 4
    assert options["sites"][-1] == {"label": "4a", "multiplicity": 4, "representative": "0, 0, 0"}
    assert [i["number"] for i in crystal.symmetry_options(166)["halls"]] == [458, 459]
    rh = crystal.symmetry_options(166, 459)
    assert rh["cell_multiplier"] == 1
    assert rh["sites"][-3] == {"label": "2c", "multiplicity": 2, "representative": "z, z, z"}
    for number, hall in [(225, 0), (231, None), (True, None), (3, False)]:
        with pytest.raises(ValueError):
            crystal.symmetry_options(number, hall)


def test_fixed_cell_inputs_and_pair_overrides():
    pytest.importorskip("pyxtal")
    from pyxtal.tolerance import Tol_matrix

    cfg = settings(**ROCKSALT, t_factor=1.3)
    assert "factor" not in cfg
    counts = {"Cl": 4, "Na": 4}
    expected, options, basis = crystal.crystal_options(cfg, counts, cfg["seed"])
    assert expected == counts and basis.index == 1
    assert options["group"] == 523 and options["use_hall"] and not options["use_asu"]
    assert options["sites"] == [["4b"], [("4a", 0, 0, 0)]]
    assert options["tm"].get_tol("Cl", "Na") == 2.4
    reference = Tol_matrix(prototype="atomic", factor=1.3)
    assert options["tm"].get_tol("Na", "Na") == reference.get_tol("Na", "Na")
    assert options["tm"].get_tol("Cl", "Cl") == reference.get_tol("Cl", "Cl")


def test_periodic_distance_including_self_images():
    from pymatgen.core import Lattice, Structure

    cfg = settings(space_group=1, element_pairs=[{"elements": ["Na", "Na"], "distance": 1.9}])
    tm = crystal.crystal_options(cfg, {"Na": 1})[1]["tm"]
    skewed = Lattice([[4, 0, 0], [4, 1.8, 0], [0, 0, 4]])
    atoms = Structure(skewed, ["Na"], [[0, 0, 0]])
    with pytest.raises(ValueError, match="Na-Na"):
        crystal.verify_constraints(None, atoms, cfg, tm=tm)
    tm.set_tol("Na", "Na", 1.8)
    crystal.verify_constraints(None, atoms, cfg, tm=tm)
    atoms = Structure(Lattice.cubic(5), ["Na", "Cl"], [[0.97, 0, 0], [0.02, 0, 0]])
    with pytest.raises(ValueError, match="Cl-Na"):
        crystal.verify_constraints(None, atoms, cfg, tm=tm)
