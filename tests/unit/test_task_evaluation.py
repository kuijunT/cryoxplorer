import csv

import pytest
from pymatgen.core import Lattice, Structure

from cryoxplorer import workflow
from cryoxplorer.evaluation.matching import match_benchmark_csv, write_formula_summary_csv, write_match_csv
from cryoxplorer.evaluation.selection import select_task_structures
from cryoxplorer.evaluation.tasks import task_match_summary


def test_actual_composition_matching_and_no_reference(task_setup, tmp_path):
    create, _, _, _ = task_setup
    root = create(generate_only=False, compositions=["Li2O", "LiO", "Li4O2"])
    assert workflow.run_task(root, "sample-001")["converged"] == 3
    from cryoxplorer.evaluation.matching import load_structure
    from cryoxplorer.records import artifact_path, candidate_records

    rows = candidate_records(root / "sample-001")
    ref = tmp_path / "li2o.cif"
    load_structure(artifact_path(root / "sample-001", rows[0]["input_path"])).to(filename=str(ref))
    csv_path = tmp_path / "references.csv"
    csv_path.write_text(f"formula,reference_cif\nLi2O,{ref}\n")
    results = match_benchmark_csv(csv_path, root, stage="both")
    assert len(results) == 6
    for result in results:
        assert result.task_id == "sample-001"
        if result.formula == "Li2O":
            assert result.is_match is True
        else:
            assert result.evaluation == "no_reference" and result.is_match is None
    summaries = task_match_summary(results)
    assert all(
        r["candidate_count"] == 3
        and r["evaluated_count"] == 2
        and r["match_count"] == 2
        and r["no_reference_count"] == 1
        for r in summaries
    )
    output = write_match_csv(results, tmp_path / "matching.csv")
    assert "task_id" in next(csv.reader(output.open()))
    write_formula_summary_csv(results, tmp_path / "summary.csv")
    no_refs = match_benchmark_csv(None, root, stage="generation")
    assert all(r.is_match is None and r.evaluation == "no_reference" for r in no_refs)
    with pytest.raises(ValueError, match="Cross-composition"):
        select_task_structures("sample-001", 1, root)
    selected = select_task_structures("sample-001", 2, root, composition="Li2O")
    assert len(selected) == 2 and all(s.composition == "Li2O" for s in selected)


def test_wrong_reference_and_task_summary_are_not_false_failures(task_setup, tmp_path):
    create, _, _, _ = task_setup
    root = create(ids=("one", "two"), compositions=["Li2O"])
    for key in ["one", "two"]:
        workflow.run_task(root, key)
    ref = tmp_path / "wrong.cif"
    Structure(Lattice.cubic(5), ["Si"], [[0, 0, 0]]).to(filename=str(ref))
    path = tmp_path / "references.csv"
    path.write_text(f"formula,reference_cif\nLi2O,{ref}\n")
    results = match_benchmark_csv(path, root, stage="generation")
    assert len(results) == 2
    assert all(r.evaluation == "reference_error" and r.is_match is None for r in results)
    summaries = task_match_summary(results)
    assert len(summaries) == 2 and all(r["candidate_count"] == 1 and r["match_count"] == 0 for r in summaries)
    assert {r.task_id for r in match_benchmark_csv(None, root, task_id="one", stage="generation")} == {"one"}
