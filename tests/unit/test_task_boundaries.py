import threading
from types import SimpleNamespace

import pytest

from cryoxplorer import records, workflow
from cryoxplorer.generation import worker as preparation_worker
from cryoxplorer.generation.frozen import freeze_candidates
from cryoxplorer.relaxation.config import RelaxationConfig


def test_duplicate_prepared_identity_is_rejected(task_setup, monkeypatch):
    create, calls, _, _ = task_setup
    root = create()
    work = root / "sample-001/.preparing"
    (work / "candidates").mkdir(parents=True)
    cell = work / "candidates/same.cell"
    cell.write_text(
        "%BLOCK LATTICE_CART\n5 0 0\n0 5 0\n0 0 5\n%ENDBLOCK LATTICE_CART\n"
        "%BLOCK POSITIONS_FRAC\nLi 0 0 0\nO .5 .5 .5\n%ENDBLOCK POSITIONS_FRAC\n"
    )
    manifest = records.read_run(root)
    result = {"kind": "candidates", "cells": [cell, cell], "resource_sha256": manifest["spec"]["generator_assets"]}
    monkeypatch.setattr(preparation_worker, "prepare_task", lambda *args, **kwargs: result)
    preparation_worker.main([str(root), "sample-001", str(work)])
    with pytest.raises(ValueError, match="duplicated"):
        freeze_candidates(root, manifest, "sample-001", threading.Event())
    assert not records.candidate_records(root / "sample-001")


def test_time_budget_is_checked_before_generator(task_setup, monkeypatch):
    create, calls, _, _ = task_setup
    root = create(max_running_time=1)
    ticks = [0]
    monkeypatch.setattr(workflow.loop, "time", SimpleNamespace(monotonic=lambda: ticks[0]))
    original = workflow.loop.verify_assets

    def verify(*args):
        original(*args)
        ticks[0] = 2

    monkeypatch.setattr(workflow.loop, "verify_assets", verify)
    result = workflow.run_task(root, "sample-001")
    assert (result["status"], result["reason"], result["attempted"]) == ("STOPPED", "time_budget", 0)
    assert not calls.exists()


def test_reserved_metadata_cannot_forge_composition(task_setup):
    create, _, _, _ = task_setup
    root = create()
    directory = root / "sample-001"
    directory.mkdir()
    with pytest.raises(ValueError, match="reserved"):
        records.commit_candidate(directory, 1, "GENERATION_FAILED", metadata={"composition": {"Li": 99}})
    assert not records.candidate_records(directory)


def test_new_cli_evaluation_outputs_task_and_composition_groups(task_setup, tmp_path):
    from cryoxplorer.evaluation.matching_cli import main as match
    from cryoxplorer.evaluation.selection_cli import main as select

    create, _, _, _ = task_setup
    root = create(generate_only=False)
    workflow.run_task(root, "sample-001")
    assert match(["--run", str(root), "--stage", "both", "--output", str(tmp_path / "report/matches.csv")]) == 0
    assert (tmp_path / "report/task_summary.csv").is_file()
    assert select(["--run", str(root), "--task-id", "sample-001", "--output", str(tmp_path / "unsafe.csv")]) == 1
    assert not (tmp_path / "unsafe.csv").exists()
    assert (
        select(
            [
                "--run",
                str(root),
                "--task-id",
                "sample-001",
                "--composition",
                "Li2O",
                "--output",
                str(tmp_path / "selected.csv"),
            ]
        )
        == 0
    )
    assert "task_id" in (tmp_path / "selected.csv").read_text().splitlines()[0]


def test_output_task_parent_symlink_is_rejected_before_run(task_setup, tmp_path):
    create, _, _, task_file = task_setup
    create()
    output = tmp_path / "unsafe-output"
    output.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (output / "tasks").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="symlinks"):
        workflow.prepare_run(
            tmp_path / "no-run",
            RelaxationConfig("ase", "ase:fake"),
            task_config=task_file,
            generate_only=True,
            output_dir=output,
        )
    assert not (tmp_path / "no-run").exists() and not list(outside.iterdir())
