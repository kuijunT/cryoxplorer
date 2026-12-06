"""Numeric tolerance is limited to scores; ordering and chemistry remain exact."""

import copy
import importlib.util
from pathlib import Path

path = Path(__file__).resolve().parents[2] / "scripts/analysis/compare_tcsp_generation.py"
spec = importlib.util.spec_from_file_location("tcsp_comparison", path)
comparison = importlib.util.module_from_spec(spec)
spec.loader.exec_module(comparison)


def test_similarity_accepts_roundoff_but_rejects_score_or_identity_changes():
    expected = {"rank": 2, "formula": "Ba1Ti1O3", "score": 0.47696110502104794}
    assert comparison.similarity_matches(dict(expected, score=0.47696110502104827), expected)
    assert not comparison.similarity_matches(dict(expected, score=expected["score"] + 1e-8), expected)
    assert not comparison.similarity_matches(dict(expected, rank=3), expected)
    assert not comparison.similarity_matches(dict(expected, formula="Ca1Ti1O3"), expected)
    assert not comparison.similarity_matches(dict(expected, score=float("nan")), expected)


def test_selection_keeps_full_order_and_filter_exact():
    expected = {
        "ranked_formulas": [
            {"rank": 1, "formula": "SrTiO3", "score": 0.0},
            {"rank": 2, "formula": "BaTiO3", "score": 1.0},
        ],
        "skipped_first_row": [{"rank": 1, "formula": "SrTiO3", "score": 0.0}],
        "top_templates": ["BaTiO3"],
        "matching_template_rows": 3,
    }
    actual = copy.deepcopy(expected)
    actual["ranked_formulas"][1]["score"] += 1e-13
    assert comparison.selection_matches(actual, expected)
    actual["ranked_formulas"].reverse()
    assert not comparison.selection_matches(actual, expected)
    actual = copy.deepcopy(expected)
    actual["top_templates"] = ["CaTiO3"]
    assert not comparison.selection_matches(actual, expected)
    actual = copy.deepcopy(expected)
    actual["matching_template_rows"] = 4
    assert not comparison.selection_matches(actual, expected)
