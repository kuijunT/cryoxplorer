"""Checks for offline analysis denominators, crystal equivalence and artifact integrity."""

import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest
from pymatgen.core import Lattice, Structure

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
spec = importlib.util.spec_from_file_location("analyze_csp", SCRIPTS / "analyze_csp.py")
analysis = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = analysis
spec.loader.exec_module(analysis)
report_spec = importlib.util.spec_from_file_location("report_csp_analysis", SCRIPTS / "report_csp_analysis.py")
report = importlib.util.module_from_spec(report_spec)
report_spec.loader.exec_module(report)
formula_spec = importlib.util.spec_from_file_location("csp_formula_report", SCRIPTS / "csp_formula_report.py")
formula_report = importlib.util.module_from_spec(formula_spec)
formula_spec.loader.exec_module(formula_report)


def crystal():
    return Structure(Lattice.cubic(4), ["Na", "Cl"], [[0, 0, 0], [0.5, 0.5, 0.5]])


def test_match_is_invariant_to_translation_supercell_and_isotropic_scale():
    reference = crystal()
    candidate = reference.copy()
    candidate.make_supercell([2, 1, 1])
    candidate.translate_sites(range(len(candidate)), [0.17, 0.31, 0.23])
    candidate.scale_lattice(candidate.volume * 3)
    result = analysis.evaluate(reference, candidate)
    assert result["match_default"]
    assert result["match_strict"]
    assert not analysis.evaluate(reference, candidate, {"absolute": analysis.StructureMatchConfig(scale=False)})[
        "match_absolute"
    ]


def test_chemistry_and_geometry_are_not_anonymous_matches():
    reference = crystal()
    other = Structure(Lattice.cubic(4), ["Na", "F"], [[0, 0, 0], [0.5, 0.5, 0.5]])
    assert not analysis.evaluate(reference, other)["match_default"]
    distorted = Structure(Lattice.cubic(4), ["Na", "Cl"], [[0, 0, 0], [0.2, 0.2, 0.2]])
    assert not analysis.evaluate(reference, distorted)["match_default"]


def test_matcher_error_remains_unknown(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("fixture matcher failure")

    monkeypatch.setattr(analysis.StructureMatchConfig, "matcher", fail)
    result = analysis.evaluate(crystal(), crystal())
    assert "match_default" not in result
    assert "fixture matcher failure" in result["match_error_default"]


def test_task_success_negative_unknown_and_empty_are_separate():
    frame = pd.DataFrame(
        {"match_default": pd.array([False, None], dtype="boolean"), "evaluation": ["evaluated", "parse_error"]}
    )
    assert report.task_outcome(frame, "match_default") == "unknown"
    assert report.task_outcome(frame.iloc[:1], "match_default") == "negative"
    assert report.task_outcome(frame.iloc[:0], "match_default") == "no_eligible_candidates"
    frame.loc[0, "match_default"] = True
    assert report.task_outcome(frame, "match_default") == "success"


def test_unconverged_is_excluded_from_primary_relaxed_denominator():
    frame = pd.DataFrame(
        {
            "stage": ["generated", "relaxed", "generated", "relaxed"],
            "status": ["CONVERGED", "CONVERGED", "NONCONVERGED", "NONCONVERGED"],
        }
    )
    assert len(report.eligible_rows(frame, "generated")) == 2
    assert len(report.eligible_rows(frame, "relaxed")) == 1


def test_candidate_and_material_denominators_and_paired_changes():
    rows = []
    for formula, count in [("NaCl", 3), ("KCl", 1)]:
        for candidate in range(count):
            for stage in ("generated", "relaxed"):
                hit = formula == "KCl" and stage == "relaxed"
                rows.append(
                    {
                        "formula": formula,
                        "level": "L1",
                        "candidate_id": f"{formula}-{candidate}",
                        "stage": stage,
                        "status": "CONVERGED",
                        "evaluation": "evaluated",
                        "enthalpy_per_atom_ev": -1.0,
                        **{f"match_{p}": hit for p in analysis.CONFIGS},
                    }
                )
    data = pd.DataFrame(rows)
    inventory = pd.DataFrame({"formula": ["NaCl", "KCl"], "level": ["L1", "L1"]})
    _, rates, transitions = report.summarize(data, inventory)
    rate = rates[(rates.level == "ALL") & (rates.preset == "default") & (rates.stage == "relaxed")].iloc[0]
    assert rate.candidate_rate_pct == 25
    assert rate.task_rate_pct == 50
    pairs = transitions[transitions.level == "ALL"].iloc[0]
    assert pairs.pairs == 4
    assert pairs.gained == 1
    assert pairs.lost == 0


def test_offline_cell_parser_and_integrity_failure(tmp_path):
    path = tmp_path / "generation" / "fixture.cell"
    path.parent.mkdir()
    path.write_text(
        "%BLOCK LATTICE_ABC\n4 4 4\n90 90 90\n%ENDBLOCK LATTICE_ABC\n"
        "%BLOCK POSITIONS_FRAC\nNa 0 0 0\nCl .5 .5 .5\n%ENDBLOCK POSITIONS_FRAC\n"
    )
    assert analysis.read_candidate(path).composition == crystal().composition
    record = {
        "schema_version": analysis.SCHEMA,
        "candidate_id": "fixture",
        "status": "GENERATED",
        "input_path": "generation/fixture.cell",
        "input_sha256": analysis.digest(path),
    }
    analysis.verify_record(record, tmp_path, "run", "symmetrix")
    path.write_text("changed fixture")
    with pytest.raises(ValueError, match="hash mismatch"):
        analysis.verify_record(record, tmp_path, "run", "symmetrix")


def test_any_relaxed_endpoint_counts_geometric_hit_even_without_convergence():
    endpoints = pd.DataFrame(
        {
            "status": ["CONVERGED", "NONCONVERGED"],
            "evaluation": ["evaluated", "evaluated"],
            "match_default": [False, True],
        }
    )
    assert formula_report.classify_formula(endpoints) == "success"
    assert formula_report.classify_formula(endpoints.iloc[:1]) == "no_match"


def test_known_invalid_endpoint_and_unexpected_data_error_are_separate():
    endpoints = pd.DataFrame(
        {
            "status": ["NONCONVERGED", "INVALID"],
            "evaluation": ["evaluated", "missing_structure"],
            "match_default": pd.array([False, None], dtype="boolean"),
        }
    )
    assert formula_report.classify_formula(endpoints) == "no_match"
    assert formula_report.classify_formula(endpoints.iloc[1:]) == "data_unavailable"
    endpoints.loc[1, "evaluation"] = "parse_error"
    assert formula_report.classify_formula(endpoints) == "data_unavailable"
    endpoints.loc[0, "match_default"] = True
    assert formula_report.classify_formula(endpoints) == "success"


def test_reference_primitive_size_is_not_conventional_cell_size(tmp_path):
    conventional = Structure.from_spacegroup("Fm-3m", Lattice.cubic(5.64), ["Na", "Cl"], [[0, 0, 0], [0.5, 0.5, 0.5]])
    path = tmp_path / "rocksalt.cif"
    conventional.to(filename=path)
    result = formula_report.reference_features(path)
    assert result["reference_cell_atoms"] == 8
    assert result["primitive_atoms"] == 2
    assert result["elements"] == 2
    assert result["composition_entropy_bits"] == pytest.approx(1)


def test_formula_summary_keeps_nonconverged_hits_and_missing_data_distinct():
    features = pd.DataFrame(
        {
            "level": ["L1", "L1", "L3", "L5", "L8"],
            "outcome": ["success", "success", "no_match", "no_match", "data_unavailable"],
            "converged_success": [True, False, False, False, False],
        }
    )
    result = formula_report.formula_summary(features).set_index("level")
    assert result.loc["L1", "success"] == 2
    assert result.loc["L1", "converged_success"] == 1
    assert result.loc["L1", "nonconverged_only_success"] == 1
    assert result.loc["L8", "data_unavailable"] == 1
    assert result.loc["L8", "no_match"] == 0
    assert result.loc["ALL", "formula_total"] == 5


def test_level_adjustment_can_separate_confounded_association():
    values = pd.Series(range(1, 11))
    success = pd.Series([False, True, True, True, True, False, False, False, False, True])
    levels = pd.Series(["L1"] * 5 + ["L8"] * 5)
    assert values.corr(success, method="spearman") < 0
    assert formula_report.within_level_correlation(values, success, levels) > 0
