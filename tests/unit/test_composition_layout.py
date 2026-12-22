"""Exercise the grouped workbench layout through the normal task execution path."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from cryoxplorer import records, workflow
from cryoxplorer.agent import artifacts, files
from cryoxplorer.evaluation.selection import select_task_structures
from cryoxplorer.store import commits


@pytest.mark.parametrize("generate_only", [True, False])
def test_grouped_outputs(task_setup, generate_only):
    create, calls, _, _ = task_setup
    root = create(
        ids=("Fe-O",),
        conditions={"chemical_system": "Fe-O"},
        compositions=["FeO", "Fe2O3", "Fe3O4", "Fe4O6", "Si", "broken"],
        generate_only=generate_only,
        group_task_outputs=True,
    )
    run = records.read_run(root)
    assert run["schema_version"] == 6
    assert run["spec"]["output_layout"] == "composition"
    output = Path(run["spec"]["output_dir"])
    directory = root / "Fe-O"
    assert workflow.run_task(root, "Fe-O")["failed"] == 2
    rows = records.candidate_records(directory)
    assert [row["atom_count"] for row in rows[:4]] == [2, 5, 7, 10]
    assert rows[4]["status"] == rows[5]["status"] == "INVALID"
    expected = ["FeO", "Fe2O3", "Fe3O4", "Fe2O3", "Si", "unclassified"]
    for row, formula in zip(rows, expected, strict=True):
        assert row["schema_version"] == 6
        assert row["input_path"] == f"{formula}/generation/{row['candidate_id']}.cell"
        assert records.artifact_path(directory, row["input_path"]).is_file()
        if "result_path" in row:
            assert row["result_path"].startswith(f"{formula}/relax/ase/{run['run_id']}/")
        if row["status"] == "INVALID":
            assert row["failed_input_path"].startswith(f"{formula}/relax/ase/{run['run_id']}/fail/")
    page = artifacts.records(root, run, {})
    assert [row["composition"] for row in page["rows"]] == expected
    if not generate_only:
        assert len(select_task_structures("Fe-O", 2, root, composition="Fe2O3")) == 2
        packed = output / "tasks" / "Fe-O" / "relax" / "ase" / run["run_id"] / "packed.res"
        assert packed.read_text().count("TITL") == 4
    entry = {"task_run": True, "systems": ["Fe-O"], "backend": "ase", "run_id": run["run_id"]}
    options = {"section": "outputs", "path": "tasks/Fe-O/Fe2O3/generation"}
    listing = files.access(root, entry, root, run, "files", options)
    assert len(listing["items"]) == 2
    with pytest.raises(PermissionError):
        files.access(root, entry, root, run, "files", {**options, "path": "tasks/Fe-O/Fe2O3/relax/ase/other"})
    assert workflow.run_task(root, "Fe-O")["status"] == "DONE"
    assert calls.read_text().splitlines() == ["Fe-O"]
    with pytest.raises(ValueError):
        records.validate_commit(directory, dict(rows[1], reduced_formula="FeO"))
    with pytest.raises(ValueError):
        records.validate_commit(directory, dict(rows[-1], reduced_formula="Li2O"))
    with pytest.raises(ValueError, match="path and hash"):
        records.validate_commit(directory, dict(rows[1], traj_path=rows[0]["input_path"]))


def test_grouped_interrupted_commit_and_legacy_cli(task_setup, monkeypatch):
    create, calls, _, _ = task_setup
    legacy = records.read_run(create())
    assert legacy["schema_version"] == 4 and "output_layout" not in legacy["spec"]
    root = create(group_task_outputs=True, mode="unconditional")
    original = commits.atomic_bytes

    def interrupt(path, data):
        original(path, data)
        if path.parent.name == "generation":
            raise RuntimeError("Simulated interruption")

    with monkeypatch.context() as patch:
        patch.setattr(commits, "atomic_bytes", interrupt)
        assert workflow.run_task(root, "sample-001")["status"] == "FAILED"
    assert workflow.run_task(root, "sample-001")["status"] == "DONE"
    assert len(records.candidate_records(root / "sample-001")) == 2
    assert len(calls.read_text().splitlines()) == 1
    manifest = json.loads((root / "run.json").read_text())
    manifest["schema_version"] = 4
    records.write_json(root / "run.json", manifest)
    with pytest.raises(ValueError, match="layout"):
        records.read_run(root)


@pytest.mark.parametrize("grouped", [True, False])
@pytest.mark.parametrize("generate_only", [True, False])
def test_task_outputs_export_and_freeze_a_single_composition(task_setup, tmp_path, grouped, generate_only):
    from cryoxplorer.agent import stages
    from cryoxplorer.relaxation.config import RelaxationConfig

    create, _, _, _ = task_setup
    root = create(
        compositions=["Li2O", "Li4O2", "LiO2"],
        generate_only=generate_only,
        group_task_outputs=grouped,
        relaxation_config=RelaxationConfig("ase", "ase:fake", keep=True),
    )
    run = records.read_run(root)
    workflow.run_task(root, "sample-001")
    rows = artifacts.records(root, run, {})["rows"]
    assert [row["composition"] for row in rows] == ["Li2O", "Li2O", "LiO2"]
    assert [row["atoms"] for row in rows] == [3, 6, 3]
    picks = [{key: row[key] for key in ("task", "attempt", "checksum")} for row in rows]
    exported = artifacts.export_rows(root, run, picks, ["cell", "res", "cif"])
    assert len(artifacts.structure(root, run, picks[1])["initial"]["elements"]) == 6
    assert set(exported[0]["files"]) == ({"cell", "cif"} if generate_only else {"cell", "res", "cif"})
    control = tmp_path / ("c" * 32)
    control.mkdir()
    with pytest.raises(ValueError, match="single composition"):
        stages.freeze(control, root, run, picks)
    stage = stages.freeze(control, root, run, picks[:2])
    assert stage["formula"] == "Li2O" and stage["count"] == 2
    source = stages.check_stage(control, run, stage["stage"], ["Li2O"])
    directory = root / "sample-001"
    original = records.candidate_records(directory)[0]
    if not generate_only:
        assert original["extxyz_path"].startswith(("Li2O/" if grouped else "") + "relax/")
    generated = records.artifact_path(directory, original["input_path"])
    if generate_only:
        assert (source / "Li2O/generation/stage-000001.cell").read_bytes() == generated.read_bytes()
    generated.write_text("tampered")
    with pytest.raises(ValueError, match="hash"):
        artifacts.export_rows(root, run, picks, ["cell"])
    with pytest.raises(ValueError, match="hash"):
        stages.freeze(control, root, run, picks[:2])


def test_grouped_agent_preview_is_frozen_and_cannot_be_downgraded(task_setup, tmp_path, monkeypatch):
    from uuid import uuid4

    from cryoxplorer.agent import manager
    from cryoxplorer.agent.resources import Resources
    from cryoxplorer.agent.service import Agent

    create, _, _, config = task_setup
    create(mode="formula", conditions={"formula": "NaCl"}, ids=("fixed-1",), compositions=["NaCl", "Na2Cl2"])
    site = Resources(tmp_path / "agent", profiles={"fixed": {"kind": "task", "path": config, "generator": "p2-fake"}})
    agent = Agent(site)
    monkeypatch.setattr(manager, "launch", lambda *args: None)
    data = {
        "id": uuid4().hex,
        "settings": {"name": "Fixed", "profile": "fixed", "options": {"num_structures": 2}, "relaxation": {}},
    }
    preview = agent.handle("validate", data)
    assert preview["output_layout"] == "composition"
    entry = agent.handle("create", {**data, "preview": preview["preview"]})
    root = Path(entry["run_dir"])
    run = records.read_run(root)
    assert preview["config_hash"] == entry["config_hash"] == run["config_hash"]
    assert run["schema_version"] == 6
    assert workflow.run_task(root, "fixed-1")["status"] == "DONE"
    output = Path(entry["output_dir"]) / "tasks/fixed-1"
    assert len(list((output / "NaCl/generation").glob("*.cell"))) == 2
    assert not (output / "generation").exists()
    assert Agent(site).handle("list", {}) == [entry]


def test_grouped_generation_without_a_structure_only_commits_the_reason(task_setup):
    create, _, _, _ = task_setup
    root = create(group_task_outputs=True, num_structures=1)
    run = records.read_run(root)
    directory = root / "sample-001"
    records.commit_candidate(directory, 1, "GENERATION_FAILED", metadata={"reason": "no_candidate"})
    row = artifacts.records(root, run, {})["rows"][0]
    assert (row["composition"], row["attempt"], row["reason"]) == ("unclassified", 1, "no_candidate")
    assert not row["initial"] and not row["result"]
    assert not (Path(run["spec"]["output_dir"]) / "tasks/sample-001/unclassified").exists()


def test_grouped_ase_trajectory_and_frame(task_setup, monkeypatch):
    from ase import Atoms
    from ase.io import write

    from cryoxplorer.relaxation.config import RelaxationConfig

    create, _, _, _ = task_setup
    root = create(
        group_task_outputs=True,
        generate_only=False,
        compositions=["Li2O"],
        relaxation_config=RelaxationConfig("ase", "ase:fake", keep=True),
    )
    original = workflow.ingest.commit_candidate

    def save_frames(*args, **kwargs):
        atoms = Atoms(
            "Li2O", cell=[5, 5, 5], pbc=True, scaled_positions=[[0, 0, 0], [0.5, 0.5, 0.5], [0.25, 0.25, 0.25]]
        )
        second = atoms.copy()
        second.set_cell([5, 5, 6], scale_atoms=True)
        write(kwargs["result"].with_suffix(".traj"), [atoms, second])
        return original(*args, **kwargs)

    monkeypatch.setattr(workflow.ingest, "commit_candidate", save_frames)
    assert workflow.run_task(root, "sample-001")["status"] == "DONE"
    run = records.read_run(root)
    row = artifacts.records(root, run, {})["rows"][0]
    pick = {key: row[key] for key in ("task", "attempt", "checksum")}
    record = records.candidate_records(root / "sample-001")[0]
    assert record["traj_path"].startswith("Li2O/relax/ase/")
    points = artifacts.trajectory(root, run, pick)["points"]
    assert [point["volume"] for point in points] == pytest.approx([125, 150])
    assert artifacts.structure(root, run, pick, frame=1)["initial"]["volume"] == pytest.approx(150)


def test_grouped_array_workers_are_independent_and_resumable(task_setup):
    from cryoxplorer.slurm.execution import submit

    create, calls, _, _ = task_setup
    root = create(ids=("first", "second"), group_task_outputs=True, compositions=["Li2O"])
    # Inspect the array without contacting Slurm, then run its actual worker command locally.
    (command,) = submit(root, workers=1, dry_run=True)
    assert "--array=0-1%1" in command
    for index in (1, 0, 1):
        subprocess.run(
            [sys.executable, "-m", "cryoxplorer.worker", str(root), "--index", str(index)],
            timeout=45,
            check=True,
        )
    assert calls.read_text().splitlines() == ["second", "first"]
    for task in ("first", "second"):
        (row,) = records.candidate_records(root / task)
        published = records.artifact_path(root / task, row["input_path"])
        assert published.parts[-5:-1] == ("tasks", task, "Li2O", "generation")
