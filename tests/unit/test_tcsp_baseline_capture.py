"""Offline harness checks; no TCSP tree, model, database or production results are accessed."""

import importlib.util
import runpy
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/analysis/tcsp_unrelaxed_baseline.py"
spec = importlib.util.spec_from_file_location("tcsp_baseline_capture", SCRIPT)
baseline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(baseline)


FAKE_MAIN = """import os
from chgnet.model import StructOptimizer

def get_relaxed_structure_and_energy(structure):
    raise AssertionError("relaxation must never execute")

relaxer = StructOptimizer()
best_template_results = {}
for formulaT in ["template"]:
    for mp_id in ["first", "second", "third"]:
        for replacementDict in [((), 1.0)]:
            temp_replaced_file = mp_id + ".cif"
            open(temp_replaced_file, "w").write("raw candidate")
            replaced_structure = mp_id
            relaxed_structure, energy = get_relaxed_structure_and_energy(replaced_structure)
            output_filepath = "never-written.cif"
            CifWriter(relaxed_structure).write_file(output_filepath)
            best_template_results[formulaT] = output_filepath
            os.remove(temp_replaced_file)
completed = True
"""


def test_line_capture_skips_all_relaxation_and_preserves_every_candidate(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # Ensure pytest restores the real module state after the standalone-script guard check.
    monkeypatch.setitem(sys.modules, "chgnet", None)
    monkeypatch.setitem(sys.modules, "chgnet.model", None)
    baseline.forbid_chgnet()
    path = tmp_path / "main.py"
    path.write_text(FAKE_MAIN)
    hooks = baseline.locate_hooks(FAKE_MAIN)
    capture = baseline.Capture(tmp_path, tmp_path, hooks)
    capture.record_selection = lambda scope: None
    capture.capture = lambda scope: capture.candidates.append(scope["replaced_structure"])
    previous = sys.gettrace()
    try:
        sys.settrace(capture.trace)
        result = runpy.run_path(str(path), run_name="__main__")
    finally:
        sys.settrace(previous)
    assert capture.candidates == ["first", "second", "third"]
    assert capture.constructor_skips == 1
    assert result["completed"] is True
    assert result["best_template_results"] == {}
    assert not list(tmp_path.glob("*.cif"))
    with pytest.raises(RuntimeError, match="CHGNet is forbidden"):
        sys.modules["chgnet.model"].StructOptimizer()


def test_changed_relaxation_tail_fails_closed():
    with pytest.raises(ValueError, match="candidate tail"):
        baseline.locate_hooks(FAKE_MAIN.replace("os.remove(temp_replaced_file)", "os.remove(other_file)"))
    with pytest.raises(ValueError, match="constructor/relaxation layout"):
        baseline.locate_hooks(FAKE_MAIN.replace("relaxer = StructOptimizer()", "relaxer = None"))


def test_reference_comparison_counts_multiplicity_and_does_not_invent_order(tmp_path):
    (tmp_path / "0.477_-8.42_sg99_Ba1Ti1O3_mp-5986.cif").write_text("relaxed reference")
    candidate = {
        "template_id": "mp-5986",
        "template_formula": "Ba1Ti1O3",
        "replacement_score": 0.47696110502104794,
        "spacegroup_before_relaxation": 99,
    }
    assert baseline.compare_reference([candidate], tmp_path)["all_passed"]
    assert not baseline.compare_reference([candidate, candidate], tmp_path)["all_passed"]
    (tmp_path / "unknown.cif").write_text("unknown")
    assert not baseline.compare_reference([candidate], tmp_path)["all_passed"]


def test_structure_validation_detects_geometry_and_species_changes():
    from pymatgen.core import Lattice, Structure

    coordinates = [[0, 0, 0], [0.5, 0.5, 0.5], [0.5, 0, 0], [0, 0.5, 0], [0, 0, 0.5]]
    template = Structure(Lattice.cubic(4), ["Ba", "Ti", "O", "O", "O"], coordinates)
    candidate = Structure(Lattice.cubic(4), ["Sr", "Ti", "O", "O", "O"], coordinates)
    result = baseline.validate_structure(candidate, template, candidate.copy(), "SrTiO3", [("Ba", "Sr")])
    assert result["all_passed"]
    changed = candidate.copy()
    changed.translate_sites([0], [0.01, 0, 0], frac_coords=True)
    result = baseline.validate_structure(candidate, template, changed, "SrTiO3", [("Ba", "Sr")])
    assert not result["all_passed"]
    assert not result["checks"]["saved_cif_roundtrip_fractional_coordinates"]
    result = baseline.validate_structure(candidate, template, candidate.copy(), "CaTiO3", [("Ba", "Ca")])
    assert not result["checks"]["composition_matches_input"]
    assert not result["checks"]["template_site_species_match_applied_mapping"]


def test_oxidation_observer_preserves_repeated_calls_and_returns(tmp_path):
    capture = baseline.Capture(tmp_path, tmp_path, {})
    namespace = {}
    source = "def guess_os(formula):\n    return {'Sr': 2}\n"
    filename = str(tmp_path / "work/BERTOS/bertos.py")
    exec(compile(source, filename, "exec"), namespace)
    previous = sys.gettrace()
    try:
        sys.settrace(capture.trace)
        for formula in ["SrTiO3", "BaTiO3", "SrTiO3"]:
            assert namespace["guess_os"](formula) == {"Sr": 2}
    finally:
        sys.settrace(previous)
    assert [row["formula"] for row in capture.oxidation_predictions] == ["SrTiO3", "BaTiO3", "SrTiO3"]
    assert [row["call_order"] for row in capture.oxidation_predictions] == [1, 2, 3]
