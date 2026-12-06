from __future__ import annotations

import csv
from pathlib import Path

import pytest
from pymatgen.core import Lattice, Structure
from pymatgen.io.cif import CifWriter

import cryoxplorer.evaluation.matching as matching_module
from cryoxplorer.evaluation import (
    RankedStructure,
    StructureMatch,
    StructureMatchConfig,
    load_structure,
    match_benchmark_csv,
    match_structures,
    save_matched_structures,
    write_match_csv,
    write_match_split_csv,
)


def write_res(path: Path, species: str = "Si") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "TITL candidate 0.001 1 -1 0 0 1 (P1) n - 1\n"
        "REM ML Relax converged True\n"
        "CELL 1.0 4 4 4 90 90 90 0.1 0.2 0.3\n"
        f"SFAC {species} -0.1\n"
        f"{species} 1 0 0 0 1.0 0.1\nEND\n",
        encoding="utf-8",
    )


def write_reference(path: Path, species: str = "Si") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    structure = Structure(Lattice.cubic(4), [species], [[0, 0, 0]])
    path.write_text(str(CifWriter(structure)), encoding="utf-8")


def test_loads_airss_extended_res_and_matches_equivalent_cif(tmp_path: Path) -> None:
    reference_path, result_path = tmp_path / "reference.cif", tmp_path / "candidate.res"
    write_reference(reference_path)
    write_res(result_path)

    matched, rms_distance, max_distance, reason = match_structures(
        load_structure(reference_path), load_structure(result_path), StructureMatchConfig()
    )

    assert matched
    assert rms_distance == 0
    assert max_distance == 0
    assert reason is None


def test_rejects_different_reduced_compositions(tmp_path: Path) -> None:
    reference_path, result_path = tmp_path / "reference.cif", tmp_path / "candidate.res"
    write_reference(reference_path, "Si")
    write_res(result_path, "Ge")

    matched, rms_distance, max_distance, reason = match_structures(reference_path, result_path)

    assert not matched
    assert rms_distance is None
    assert max_distance is None
    assert reason == "reduced compositions differ"


def test_matches_benchmark_and_writes_csv(tmp_path: Path, result_store) -> None:
    reference_path = tmp_path / "references" / "Si.cif"
    write_reference(reference_path)
    from cryoxplorer.records import commit_candidate

    run = result_store()
    raw = tmp_path / "candidate.cell"
    raw.write_text("Si input")
    res = tmp_path / "candidate.res"
    write_res(res)
    commit_candidate(run / "Si", 1, "CONVERGED", raw=raw, result=res)
    benchmark_path = tmp_path / "benchmark.csv"
    with benchmark_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["formula", "reference_cif"])
        writer.writeheader()
        writer.writerow({"formula": "Si", "reference_cif": str(reference_path)})

    results = match_benchmark_csv(benchmark_path, run)
    output_path = write_match_csv(results, tmp_path / "report.csv")

    assert len(results) == 1
    assert results[0].candidate_id == "candidate"
    assert results[0].is_match
    assert "candidate" in output_path.read_text(encoding="utf-8")
    assert "saved_candidate_path" in output_path.read_text(encoding="utf-8")


def test_saves_successful_candidates_and_records_saved_paths(tmp_path: Path) -> None:
    source = tmp_path / "run" / "Si-001.res"
    source.parent.mkdir(parents=True)
    source.write_text("candidate\n", encoding="utf-8")
    results = [
        StructureMatch("Si", "Si-001", None, source, True, 0.0, 0.0),
        StructureMatch("Si", "Si-002", None, source, False, None, None),
    ]

    saved = save_matched_structures(results, tmp_path / "saved")

    assert saved[0].saved_candidate_path == (tmp_path / "saved" / "relax" / "Si" / "Si-001.res").resolve()
    assert saved[0].saved_candidate_path.is_file()
    assert saved[1].saved_candidate_path is None


def test_splits_top_n_groups_by_any_successful_match(tmp_path: Path) -> None:
    reference = tmp_path / "reference.cif"
    successful = [
        StructureMatch("Si", "Si-001", reference, tmp_path / "Si-001.res", False, None, None),
        StructureMatch("Si", "Si-002", reference, tmp_path / "Si-002.res", True, 0.0, 0.0),
    ]
    failed = [
        StructureMatch("Ge", "Ge-001", reference, tmp_path / "Ge-001.res", False, None, None),
        StructureMatch("Ge", "Ge-002", reference, tmp_path / "Ge-002.res", False, None, None),
    ]

    success_path, fail_path = write_match_split_csv(
        successful + failed, tmp_path / "success.csv", tmp_path / "fail.csv"
    )

    with success_path.open(encoding="utf-8", newline="") as handle:
        success_rows = list(csv.DictReader(handle))
    with fail_path.open(encoding="utf-8", newline="") as handle:
        fail_rows = list(csv.DictReader(handle))
    assert len(success_rows) == 2
    assert len(fail_rows) == 2
    assert {row["status"] for row in success_rows} == {"success"}
    assert {row["status"] for row in fail_rows} == {"fail"}
    assert set(success_rows[0]) == set(fail_rows[0])


def test_reports_empty_reference_path_without_aborting(tmp_path: Path) -> None:
    benchmark_path = tmp_path / "benchmark.csv"
    benchmark_path.write_text("formula,reference_cif\nSi,\n", encoding="utf-8")

    results = match_benchmark_csv(benchmark_path, tmp_path / "structures")

    assert len(results) == 1
    assert not results[0].is_match
    assert results[0].reference_path is None
    assert results[0].reason == "benchmark CSV 的 reference_cif 为空"


def test_reports_missing_reference_value_without_attribute_error(tmp_path: Path) -> None:
    benchmark_path = tmp_path / "benchmark.csv"
    benchmark_path.write_text("formula,reference_cif\nSi\n", encoding="utf-8")

    results = match_benchmark_csv(benchmark_path, tmp_path / "structures")

    assert len(results) == 1
    assert results[0].reason == "benchmark CSV 的 reference_cif 为空"


def test_treats_unavailable_reference_marker_as_missing(tmp_path: Path) -> None:
    benchmark_path = tmp_path / "benchmark.csv"
    benchmark_path.write_text("formula,reference_cif\nSi,无\n", encoding="utf-8")

    results = match_benchmark_csv(benchmark_path, tmp_path / "structures")

    assert len(results) == 1
    assert results[0].reference_path is None
    assert results[0].reason == "benchmark CSV 的 reference_cif 为空"


def test_rejects_header_only_benchmark_csv(tmp_path: Path) -> None:
    benchmark_path = tmp_path / "benchmark.csv"
    benchmark_path.write_text("formula,reference_cif\n", encoding="utf-8")

    with pytest.raises(ValueError, match="没有数据行"):
        match_benchmark_csv(benchmark_path, tmp_path / "structures")


def test_reports_missing_benchmark_columns(tmp_path: Path) -> None:
    benchmark_path = tmp_path / "benchmark.csv"
    benchmark_path.write_text("formula\nSi\n", encoding="utf-8")

    with pytest.raises(ValueError, match="缺少列：reference_cif"):
        match_benchmark_csv(benchmark_path, tmp_path / "structures")


def test_reports_empty_formula_without_aborting(tmp_path: Path) -> None:
    reference_path = tmp_path / "reference.cif"
    benchmark_path = tmp_path / "benchmark.csv"
    benchmark_path.write_text(f"formula,reference_cif\n,{reference_path}\n", encoding="utf-8")

    results = match_benchmark_csv(benchmark_path, tmp_path / "structures")

    assert len(results) == 1
    assert results[0].reference_path == reference_path
    assert results[0].reason == "benchmark CSV 的 formula 为空"


def test_reuses_one_matcher_for_ranked_candidates(monkeypatch, tmp_path: Path) -> None:
    structure = Structure(Lattice.cubic(4), ["Si"], [[0, 0, 0]])
    matcher_calls = 0

    class FakeMatcher:
        def get_rms_dist(self, reference, candidate):
            return 0.0, 0.0

    def fake_matcher(self):
        nonlocal matcher_calls
        matcher_calls += 1
        return FakeMatcher()

    monkeypatch.setattr(matching_module, "load_structure", lambda path: structure)
    monkeypatch.setattr(StructureMatchConfig, "matcher", fake_matcher)
    ranked = [
        RankedStructure("Si-001", tmp_path / "Si-001.res", -1.0, 1),
        RankedStructure("Si-002", tmp_path / "Si-002.res", -0.9, 1),
    ]

    results = matching_module.match_ranked_structures("Si", tmp_path / "reference.cif", ranked, StructureMatchConfig())

    assert matcher_calls == 1
    assert all(result.is_match for result in results)
