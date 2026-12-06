import pytest
from scripts.import_legacy_run import import_legacy, import_legacy_level

from cryoxplorer.records import candidate_records, progress
from cryoxplorer.workflow import run_formula


def test_legacy_import_preserves_sources_and_does_not_invent_convergence(tmp_path):
    source = tmp_path / "old/generation"
    source.mkdir(parents=True)
    results = tmp_path / "old/relax/symmetrix/old-id"
    results.mkdir(parents=True)
    (source / "Si-001.cell").write_text("Si initial")
    (source / "Si-002.cell").write_text("Si second initial")
    res = results / "Si-001.res"
    res.write_text(
        "TITL Si-001 0 64 -1 0 0 1\nREM ML Relax converged True\nCELL 1 4 4 4 90 90 90\nSFAC Si\nSi 1 0 0 0 1\nEND\n"
    )
    before = {p: p.read_bytes() for p in (source.parent).rglob("*") if p.is_file()}
    root = import_legacy(source, tmp_path / "imported", "Si", results)
    assert progress(root / "Si")["converged"] == 1
    assert [row["status"] for row in candidate_records(root / "Si")] == ["CONVERGED", "GENERATED"]
    assert all(p.read_bytes() == data for p, data in before.items())
    with pytest.raises(ValueError, match="read-only"):
        run_formula(root, "Si")


def test_legacy_import_refuses_destination_inside_sources(tmp_path):
    source = tmp_path / "old"
    source.mkdir()
    with pytest.raises(ValueError, match="outside"):
        import_legacy(source, source / "nested", "Si", tmp_path / "results")


def make_historical_formula(root, formula, run_id):
    from cryoxplorer.records import write_json

    generation = root / formula / "generation"
    generation.mkdir(parents=True)
    for index in (1, 2):
        (generation / f"{formula}-{index}.cell").write_text(f"{formula} initial {index}")
    result = root / formula / "relax/symmetrix" / run_id
    result.mkdir(parents=True)
    (result / f"{formula}-1.res").write_text(
        f"TITL {formula}-1 0 64 -1 0 0 1\nREM ML Relax converged True\n"
        f"CELL 1 4 4 4 90 90 90\nSFAC {formula}\n{formula} 1 0 0 0 1\nEND\n"
    )
    write_json(
        result / "summary.json",
        {
            "status": "COMPLETE",
            "input_count": 2,
            "converged_count": 1,
            "failed_count": 1,
            "failed_candidate_ids": [f"{formula}-2"],
        },
    )
    return result


def test_level_import_produces_one_matchable_run_and_preserves_known_failures(tmp_path):
    from cryoxplorer.evaluation import select_lowest_energy_structures
    from cryoxplorer.records import read_run

    source = tmp_path / "old"
    for formula in ("Si", "Ge"):
        make_historical_formula(source, formula, "selected")
        # A second run must not be selected implicitly by directory order or modification time.
        extra = source / formula / "relax/symmetrix/unselected"
        extra.mkdir()
    before = {p: p.read_bytes() for p in source.rglob("*") if p.is_file()}
    imported = import_legacy_level(source, tmp_path / "imported", {"Si": "selected", "Ge": "selected"})
    assert set(read_run(imported)["spec"]["formulas"]) == {"Si", "Ge"}
    for formula in ("Si", "Ge"):
        counts = progress(imported / formula)
        assert (counts["attempted"], counts["converged"], counts["failed"]) == (2, 1, 1)
        assert candidate_records(imported / formula)[1]["status"] == "INVALID"
        assert select_lowest_energy_structures(formula, 1, imported)[0].candidate_id == f"{formula}-1"
        assert (imported / "inputs/legacy" / formula / "summary.json").is_file()
    assert all(p.read_bytes() == data for p, data in before.items())


def test_level_import_count_mismatch_is_not_published(tmp_path):
    import json

    source = tmp_path / "old"
    result = make_historical_formula(source, "Si", "selected")
    path = result / "summary.json"
    summary = json.loads(path.read_text())
    summary.update(converged_count=2, failed_count=0)
    path.write_text(json.dumps(summary))
    destination = tmp_path / "imported"
    with pytest.raises(ValueError, match="counts disagree"):
        import_legacy_level(source, destination, {"Si": "selected"})
    assert not destination.exists()


def test_level_import_requires_completed_explicit_sources(tmp_path):
    import json

    source = tmp_path / "old"
    with pytest.raises(ValueError, match="nonempty"):
        import_legacy_level(source, tmp_path / "imported", {})
    result = make_historical_formula(source, "Si", "selected")
    path = result / "summary.json"
    summary = json.loads(path.read_text())
    summary["status"] = "RUNNING"
    path.write_text(json.dumps(summary))
    with pytest.raises(ValueError, match="not complete"):
        import_legacy_level(source, tmp_path / "imported", {"Si": "selected"})
