"""Exercise stage matching against disposable committed stores, without calculators or MP access."""

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest
from pymatgen.core import Lattice, Structure

from cryoxplorer.evaluation import matching as matching
from cryoxplorer.evaluation import matching_cli as cli
from cryoxplorer.records import commit_candidate, read_run


def add_candidate(
    run, directory, formula, name, *, generated_hit=False, relaxed_hit=False, status="CONVERGED", energy=-1
):
    raw = directory / f"{name}.cell"
    raw.write_text(
        "%BLOCK LATTICE_ABC\n4 4 "
        + ("4" if generated_hit else "12")
        + f"\n90 90 90\n%ENDBLOCK LATTICE_ABC\n%BLOCK POSITIONS_FRAC\n{formula} 0 0 0\n"
        "%ENDBLOCK POSITIONS_FRAC\n"
    )
    result = directory / f"{name}.res"
    result.write_text(
        f"TITL {name} 0.001 64 {energy} 0 0 1 (P1)\n"
        f"REM ML Relax converged {status == 'CONVERGED'}\n"
        f"CELL 1 4 4 {4 if relaxed_hit else 12} 90 90 90\n"
        f"SFAC {formula}\n{formula} 1 0 0 0 1\nEND\n"
    )
    attempt = len(list((run / formula / "records").glob("a*.json"))) + 1
    return commit_candidate(run / formula, attempt, status, raw=raw, result=result if status != "GENERATED" else None)


@pytest.fixture
def stage_store(tmp_path, result_store):
    run = result_store(("Si", "Ge"))
    add_candidate(run, tmp_path, "Si", "Si-a", relaxed_hit=True, energy=-1)
    add_candidate(run, tmp_path, "Si", "Si-b", energy=-2)
    add_candidate(run, tmp_path, "Si", "Si-c", relaxed_hit=True, status="NONCONVERGED", energy=-3)
    add_candidate(run, tmp_path, "Ge", "Ge-a", generated_hit=True)
    benchmark = tmp_path / "benchmark.csv"
    with benchmark.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["formula", "reference_cif"])
        for formula in ("Si", "Ge"):
            reference = tmp_path / f"{formula}.cif"
            Structure(Lattice.cubic(4), [formula], [[0, 0, 0]]).to(filename=reference)
            writer.writerow([formula, reference])
    return run, benchmark


def read_csv(path):
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def test_both_stages_group_by_formula_and_stage_and_exclude_nonconverged_endpoints(stage_store):
    run, benchmark = stage_store
    results = matching.match_benchmark_csv(benchmark, run, stage="both")
    assert [(r.formula, r.stage, r.candidate_id) for r in results] == [
        ("Ge", "generation", "Ge-a"),
        ("Ge", "relax", "Ge-a"),
        ("Si", "generation", "Si-a"),
        ("Si", "generation", "Si-b"),
        ("Si", "generation", "Si-c"),
        ("Si", "relax", "Si-b"),
        ("Si", "relax", "Si-a"),
    ]
    assert [r.is_match for r in results] == [True, False, False, False, False, False, True]
    assert all(r.enthalpy_per_atom_ev is None for r in results if r.stage == "generation")


def test_default_all_and_numeric_top_n_select_different_relaxed_subsets(stage_store):
    run, benchmark = stage_store
    all_results = matching.match_benchmark_csv(benchmark, run)
    assert len(all_results) == 3
    assert any(r.formula == "Si" and r.is_match for r in all_results)
    top = matching.match_benchmark_csv(benchmark, run, n=1)
    assert [r.candidate_id for r in top] == ["Ge-a", "Si-b"]
    assert all(r.is_match is False for r in top)


def test_generated_only_commit_is_readable_without_relaxed_output(tmp_path, result_store):
    run = result_store()
    add_candidate(run, tmp_path, "Si", "Si-only", generated_hit=True, status="GENERATED")
    ref = tmp_path / "ref.cif"
    Structure(Lattice.cubic(4), ["Si"], [[0, 0, 0]]).to(filename=ref)
    benchmark = tmp_path / "b.csv"
    benchmark.write_text(f"formula,reference_cif\nSi,{ref}\n")
    results = matching.match_benchmark_csv(benchmark, run, stage="both")
    assert results[0].stage == "generation" and results[0].is_match is True
    assert results[1].stage == "relax" and results[1].is_match is None
    assert results[1].evaluation == "no_candidates"


def test_cli_exports_grouped_csv_summary_and_stage_structure_directories(stage_store, tmp_path):
    run, benchmark = stage_store
    output = tmp_path / "report" / "matches.csv"
    structures = tmp_path / "export"
    assert (
        cli.main(
            [
                "--csv",
                str(benchmark),
                "--run",
                str(run),
                "--stage",
                "both",
                "--top-n",
                "all",
                "--output",
                str(output),
                "--structures-output-dir",
                str(structures),
            ]
        )
        == 0
    )
    rows = read_csv(output)
    assert len(rows) == 7
    assert [(r["formula"], r["stage"]) for r in rows] == [
        ("Ge", "generation"),
        ("Ge", "relax"),
        ("Si", "generation"),
        ("Si", "generation"),
        ("Si", "generation"),
        ("Si", "relax"),
        ("Si", "relax"),
    ]
    assert {(r["formula"], r["stage"]) for r in read_csv(output.with_name("success.csv"))} == {
        ("Ge", "generation"),
        ("Si", "relax"),
    }
    assert {(r["formula"], r["stage"]) for r in read_csv(output.with_name("fail.csv"))} == {
        ("Ge", "relax"),
        ("Si", "generation"),
    }
    summary = read_csv(output.with_name("formula_summary.csv"))
    assert [(r["formula"], r["stage"], r["status"]) for r in summary] == [
        ("Ge", "generation", "success"),
        ("Ge", "relax", "fail"),
        ("Si", "generation", "fail"),
        ("Si", "relax", "success"),
    ]
    assert {p.relative_to(structures).as_posix() for p in structures.rglob("*") if p.is_file()} == {
        "generation/Ge/Ge-a.cell",
        "relax/Si/Si-a.res",
    }
    assert all(Path(r["saved_candidate_path"]).is_file() for r in rows if r["is_match"] == "True")


def test_corrupt_commit_does_not_hide_other_candidates_or_become_false(stage_store):
    run, benchmark = stage_store
    output = Path(read_run(run)["spec"]["output_dir"])
    (output / "Si/generation/Si-a.cell").write_text("tampered")
    results = matching.match_benchmark_csv(benchmark, run, stage="both")
    bad = [r for r in results if r.candidate_id == "Si-a"]
    assert len(bad) == 2
    assert all(r.is_match is None and r.evaluation == "integrity_error" for r in bad)
    assert any(r.candidate_id == "Si-b" and r.is_match is False for r in results)
    summaries = matching.match_summary(results)
    assert all(r["status"] == "unknown" for r in summaries if r["formula"] == "Si")


def test_bad_json_commit_is_recorded_without_aborting_formula(stage_store):
    run, benchmark = stage_store
    (run / "Si/records/a99999999.json").write_text("broken json")
    results = matching.match_benchmark_csv(benchmark, run, stage="both")
    assert any(r.candidate_id == "Si-a" and r.stage == "relax" and r.is_match for r in results)
    errors = [r for r in results if r.evaluation == "integrity_error"]
    assert len(errors) == 2
    assert all("a99999999.json" in r.reason and r.is_match is None for r in errors)


def test_unknown_formula_groups_not_written_as_failures(tmp_path):
    rows = [
        matching.StructureMatch(
            "Si", "a", None, None, None, None, None, evaluation="parse_error", reason="bad structure"
        )
    ]
    _, fail = matching.write_match_split_csv(rows, tmp_path / "success.csv", tmp_path / "fail.csv")
    assert read_csv(fail) == []
    output = matching.write_match_csv(rows, tmp_path / "matches.csv")
    assert read_csv(output)[0]["is_match"] == ""
    assert matching.match_summary(rows)[0]["status"] == "unknown"


def test_cell_parse_and_matcher_exceptions_are_unknown(monkeypatch, tmp_path):
    reference = Structure(Lattice.cubic(4), ["Si"], [[0, 0, 0]])
    path = tmp_path / "bad.cell"
    path.write_text("not a crystal")
    row = matching.StructureMatch("Si", "bad", None, path, None, None, None, stage="generation")
    result = matching._evaluate_candidate(row, reference, matching.StructureMatchConfig().matcher())
    assert result.is_match is None and result.evaluation == "parse_error"
    monkeypatch.setattr(matching, "load_structure", lambda path: reference)

    class BrokenMatcher:
        def get_rms_dist(self, *args):
            raise RuntimeError("numerical fixture error")

    result = matching._evaluate_candidate(row, reference, BrokenMatcher())
    assert result.is_match is None and result.evaluation == "match_error"


@pytest.mark.parametrize("stage", ["generation", "both"])
def test_numeric_top_n_rejected_for_unranked_stages(stage, tmp_path):
    base = ["--csv", "b.csv", "--run", "run", "--output", "out.csv", "--stage", stage, "--top-n", "2"]
    with pytest.raises(SystemExit) as error:
        cli.parse_args(base)
    assert error.value.code == 2
    with pytest.raises(ValueError, match="仅用于"):
        matching.match_benchmark_csv(tmp_path / "b.csv", tmp_path, n=2, stage=stage)


@pytest.mark.parametrize("value", ["0", "-1", "nonsense"])
def test_invalid_top_n_is_rejected(value):
    with pytest.raises(SystemExit):
        cli.parse_args(["--csv", "b.csv", "--run", "run", "--output", "out.csv", "--top-n", value])


def test_output_collision_is_rejected_before_overwriting_or_matching(monkeypatch, tmp_path):
    path = tmp_path / "formula_summary.csv"
    path.write_text("keep existing report")
    monkeypatch.setattr(cli, "match_benchmark_csv", lambda **kwargs: pytest.fail("must validate paths first"))
    assert cli.main(["--csv", "b.csv", "--run", "run", "--output", str(path)]) == 1
    assert path.read_text() == "keep existing report"


def test_shared_run_manifest_read_once_for_a_full_batch(monkeypatch, stage_store):
    run, benchmark = stage_store
    original = matching.read_run
    calls = []

    def tracked(path):
        calls.append(path)
        return original(path)

    monkeypatch.setattr(matching, "read_run", tracked)
    matching.match_benchmark_csv(benchmark, run, stage="both")
    assert calls == [run.resolve()]


def test_missing_reference_is_unknown_for_each_requested_stage(stage_store, tmp_path):
    run, _ = stage_store
    benchmark = tmp_path / "missing.csv"
    benchmark.write_text("formula,reference_cif\nSi,\n")
    rows = matching.match_benchmark_csv(benchmark, run, stage="both")
    assert [row.stage for row in rows] == ["generation", "relax"]
    assert all(row.is_match is None and row.evaluation == "reference_error" for row in rows)


def test_duplicate_normalized_formula_and_reference_rejected(stage_store):
    run, benchmark = stage_store
    rows = read_csv(benchmark)
    reference = rows[0]["reference_cif"]
    benchmark.write_text(f"formula,reference_cif\nSi,{reference}\nSi1,{reference}\n")
    with pytest.raises(ValueError, match="重复"):
        matching.match_benchmark_csv(benchmark, run)


def test_not_enough_ranked_candidates_is_unknown(stage_store):
    run, benchmark = stage_store
    rows = matching.match_benchmark_csv(benchmark, run, n=10)
    assert all(row.is_match is None and row.evaluation == "insufficient_candidates" for row in rows)
    assert all(row["status"] == "unknown" for row in matching.match_summary(rows))


def test_writers_keep_stages_contiguous_even_for_unsorted_results(stage_store, tmp_path):
    run, benchmark = stage_store
    rows = matching.match_benchmark_csv(benchmark, run, stage="both")
    path = matching.write_match_csv(reversed(rows), tmp_path / "sorted.csv")
    assert [(row["formula"], row["stage"], row["candidate_id"]) for row in read_csv(path)] == [
        (row.formula, row.stage, row.candidate_id) for row in rows
    ]


def test_real_cli_process_matches_both_stages_without_calculator(stage_store, tmp_path):
    run, benchmark = stage_store
    output = tmp_path / "subprocess" / "matches.csv"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "cryoxplorer.cli",
            "match",
            "--csv",
            str(benchmark),
            "--run",
            str(run),
            "--stage",
            "both",
            "--output",
            str(output),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert len(read_csv(output)) == 7
    assert len(read_csv(output.with_name("formula_summary.csv"))) == 4


def test_malformed_run_is_reported_without_traceback(stage_store):
    run, benchmark = stage_store
    (run / "run.json").write_text("null")
    rows = matching.match_benchmark_csv(benchmark, run, stage="both")
    assert len(rows) == 4
    assert all(row.is_match is None and row.evaluation == "run_error" for row in rows)


def test_malformed_record_status_does_not_break_error_reporting(stage_store):
    run, benchmark = stage_store
    (run / "Si/records/a99999999.json").write_text(
        json.dumps(
            {
                "attempt": 99999999,
                "status": {},
                "candidate_id": [],
            }
        )
    )
    rows = matching.match_benchmark_csv(benchmark, run, stage="both")
    errors = [row for row in rows if row.evaluation == "integrity_error"]
    assert len(errors) == 2
    assert all(row.is_match is None for row in errors)
