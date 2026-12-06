import json
import threading

import pytest

from cryoxplorer import records, workflow
from cryoxplorer.generation.frozen import read_prepared
from cryoxplorer.locking import file_lock
from cryoxplorer.store import commits as commit_store


@pytest.mark.parametrize("fault", ["intent", "artifact", "terminal", "after_commit"])
@pytest.mark.parametrize("generate_only", [True, False])
def test_task_publication_fault_recovery(task_setup, monkeypatch, fault, generate_only):
    create, calls, _, _ = task_setup
    root = create(generate_only=generate_only)
    original_json, original_bytes, original_commit = (
        commit_store.write_json,
        commit_store.atomic_bytes,
        workflow.ingest.commit_candidate,
    )

    def write_json(path, value):
        if fault == "terminal" and path.name == "a00000001.json":
            raise RuntimeError("P2 terminal failure")
        original_json(path, value)
        if fault == "intent" and path.name == ".a00000001.json.pending":
            raise RuntimeError("P2 intent failure")

    def atomic_bytes(path, value):
        original_bytes(path, value)
        if fault == "artifact" and path.parent.name == "generation":
            raise RuntimeError("P2 artifact failure")

    def commit(*args, **kwargs):
        result = original_commit(*args, **kwargs)
        if fault == "after_commit" and args[1] == 1:
            raise RuntimeError("P2 progress failure")
        return result

    monkeypatch.setattr(commit_store, "write_json", write_json)
    monkeypatch.setattr(commit_store, "atomic_bytes", atomic_bytes)
    monkeypatch.setattr(workflow.ingest, "commit_candidate", commit)
    result = workflow.run_task(root, "sample-001")
    assert result["status"] == "FAILED"
    directory = root / "sample-001"
    assert (directory / ".prepared/prepared.json").is_file()
    committed = {p: p.read_bytes() for p in (directory / "records").glob("a*.json")}
    if fault != "after_commit":
        intent = json.loads((directory / "records/.a00000001.json.pending").read_text())
        assert intent["task_id"] == "sample-001" and intent["run_id"] == records.read_run(root)["run_id"]
        assert not committed
    else:
        assert len(committed) == 1
    monkeypatch.setattr(commit_store, "write_json", original_json)
    monkeypatch.setattr(commit_store, "atomic_bytes", original_bytes)
    monkeypatch.setattr(workflow.ingest, "commit_candidate", original_commit)
    result = workflow.run_task(root, "sample-001")
    assert (result["status"], result["attempted"]) == ("DONE", 2)
    assert len(records.candidate_records(directory)) == 2
    assert all(p.read_bytes() == data for p, data in committed.items())
    assert calls.read_text().splitlines() == ["sample-001"]
    assert not list((directory / "records").glob("*.pending"))


def test_corrupt_progress_rebuilds_and_duplicate_commit_is_strict(task_setup):
    create, calls, _, _ = task_setup
    root = create()
    workflow.run_task(root, "sample-001")
    directory = root / "sample-001"
    before = {p: p.read_bytes() for p in (directory / "records").glob("a*.json")}
    (directory / "progress.json").write_text("not JSON")
    assert workflow.run_task(root, "sample-001")["attempted"] == 2
    row = records.candidate_records(directory)[0]
    source = records.artifact_path(directory, row["input_path"])
    assert records.commit_candidate(directory, 1, "GENERATED", raw=source) == row
    with pytest.raises(ValueError, match="Duplicate candidate"):
        records.commit_candidate(directory, 1, "INVALID", raw=source)
    assert all(p.read_bytes() == data for p, data in before.items())
    assert calls.read_text().splitlines() == ["sample-001"]


@pytest.mark.parametrize("corruption", ["resource", "frozen", "committed", "identity"])
def test_corruption_is_not_regenerated(task_setup, corruption):
    create, calls, resource, _ = task_setup
    root = create()
    workflow.run_task(root, "sample-001")
    directory = root / "sample-001"
    row = records.candidate_records(directory)[0]
    if corruption == "resource":
        resource.write_text("changed resource")
    elif corruption == "frozen":
        library = read_prepared(directory / ".prepared", records.read_run(root), "sample-001")[0]
        from pathlib import Path

        Path(library[0]["path"]).write_text("changed frozen CELL")
    elif corruption == "committed":
        records.artifact_path(directory, row["input_path"]).write_text("changed public CELL")
    else:
        path = directory / "records/a00000001.json"
        row["task_id"] = "another-task"
        records.write_json(path, row)
    if corruption in {"committed", "identity"}:
        with pytest.raises(ValueError):
            workflow.run_task(root, "sample-001")
    else:
        assert workflow.run_task(root, "sample-001")["status"] == "FAILED"
    assert calls.read_text().splitlines() == ["sample-001"]


def test_task_lock_and_cancelled_preparation(task_setup):
    create, calls, _, _ = task_setup
    root = create()
    with file_lock(root / ".locks/sample-001.lock"):
        with pytest.raises(RuntimeError, match="锁"):
            workflow.run_task(root, "sample-001")
    cancelled = threading.Event()
    cancelled.set()
    result = workflow.run_task(root, "sample-001", cancelled)
    assert (result["status"], result["reason"]) == ("STOPPED", "interrupted")
    assert not calls.exists()
    assert workflow.run_task(root, "sample-001")["status"] == "DONE"


@pytest.mark.parametrize("case", ["partial", "all_invalid", "empty", "failure"])
def test_pool_counts_and_preparation_failures(task_setup, case):
    create, calls, _, _ = task_setup
    pool = {"partial": ["Li2O"], "all_invalid": ["Si", "broken"], "empty": []}.get(case)
    root = create(compositions=pool, num_structures=5, fail=case == "failure")
    result = workflow.run_task(root, "sample-001")
    if case in {"empty", "failure"}:
        assert result["status"] == "FAILED" and result["attempted"] == 0
        assert not records.candidate_records(root / "sample-001")
    else:
        assert result["status"] == "DONE" and result["reason"] == "inputs_exhausted"
        assert result["requested_count"] == 5
        assert result["produced_count"] == (1 if case == "partial" else 2)
        assert result["valid_candidate_count"] == (1 if case == "partial" else 0)


def test_frozen_checkpoint_survives_interruption_before_promotion(task_setup, monkeypatch):
    from pathlib import Path

    create, calls, _, _ = task_setup
    root = create()
    original = Path.rename

    def rename(self, destination):
        if self.name == ".preparing":
            raise RuntimeError("stop before frozen promotion")
        return original(self, destination)

    monkeypatch.setattr(Path, "rename", rename)
    assert workflow.run_task(root, "sample-001")["status"] == "FAILED"
    assert (root / "sample-001/.preparing/prepared.json").is_file()
    monkeypatch.setattr(Path, "rename", original)
    assert workflow.run_task(root, "sample-001")["status"] == "DONE"
    assert calls.read_text().splitlines() == ["sample-001"]
