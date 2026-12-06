import hashlib
import json
from pathlib import Path

import pytest
from scripts.restore_workflow_layout import restore_layout

from cryoxplorer import cli, records
from cryoxplorer.evaluation import select_lowest_energy_structures
from cryoxplorer.records import artifact_path, candidate_records, formula_paths, read_run
from cryoxplorer.store import commits as commit_store
from cryoxplorer.workflow import run_formula


def test_generation_only_preserves_names_seed_and_single_candidate_directory(make_run):
    root = make_run(target=None, max_attempts=2, generate_only=True)
    assert run_formula(root, "Si")["generated"] == 2
    output, relaxation = formula_paths(root / "Si")
    assert (output / "Si.cell").read_text().startswith("#FORMULA=Si\n")
    assert sorted(p.name for p in (output / "generation").iterdir()) == ["Si-1.cell", "Si-2.cell"]
    assert not (output / "generation-orig").exists()
    assert all("original_path" not in row and "original_sha256" not in row for row in candidate_records(root / "Si"))
    assert not (output / "relax").exists()
    assert not (root / "Si/candidates").exists()
    assert not (root / "Si/results").exists()


def test_results_failures_log_summary_and_packed_res_follow_old_layout(make_run, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "alternate")
    root = make_run(target=1)
    assert run_formula(root, "Si")["converged"] == 1
    output, relaxation = formula_paths(root / "Si")
    assert (relaxation / "fail/Si-1.res").is_file()
    assert (relaxation / "fail/Si-1.cell").is_file()
    assert (relaxation / "Si-2.res").read_text().startswith("TITL Si-2 ")
    assert (relaxation / "packed.res").read_bytes() == (relaxation / "Si-2.res").read_bytes()
    assert '"event": "ap_end"' in (relaxation / "ap.log").read_text()
    summary = json.loads((relaxation / "summary.json").read_text())
    assert (summary["input_count"], summary["output_count"], summary["failed_count"]) == (2, 1, 1)
    assert summary["goal_reached"] is True
    assert select_lowest_energy_structures("Si", 1, root)[0].candidate_id == "Si-2"
    assert len(list((output / "generation").glob("*.cell"))) == 2


def test_publish_collision_never_overwrites_even_identical_input(result_store, tmp_path):
    root = result_store()
    raw = tmp_path / "Si-native.cell"
    raw.write_text("frozen input")
    target = artifact_path(root / "Si", "generation/Si-native.cell")
    target.parent.mkdir(parents=True)
    target.write_bytes(raw.read_bytes())
    with pytest.raises(FileExistsError, match="overwrite"):
        records.commit_candidate(root / "Si", 1, "GENERATED", raw=raw)
    assert records.progress(root / "Si")["attempted"] == 0
    assert target.read_text() == "frozen input"


def test_publication_intent_recovers_crash_between_artifact_writes(result_store, tmp_path, monkeypatch):
    root = result_store()
    raw = tmp_path / "Si-native.cell"
    raw.write_text("frozen input")
    original = commit_store.atomic_bytes

    def interrupted(path, data):
        original(path, data)
        if path.name == "Si-native.cell":
            raise RuntimeError("simulated crash after input publish")

    monkeypatch.setattr(commit_store, "atomic_bytes", interrupted)
    with pytest.raises(RuntimeError, match="simulated crash"):
        records.commit_candidate(root / "Si", 1, "GENERATED", raw=raw)
    assert records.progress(root / "Si")["attempted"] == 0
    monkeypatch.setattr(commit_store, "atomic_bytes", original)
    records.commit_candidate(root / "Si", 1, "GENERATED", raw=raw)
    assert records.progress(root / "Si")["generated"] == 1
    assert not list((root / "Si/records").glob("*.pending"))


def test_replay_reuses_frozen_library_in_same_output_and_preserves_names(make_run, tmp_path, fake_ap):
    from cryoxplorer.relaxation.config import RelaxationConfig
    from cryoxplorer.workflow import RunOptions, prepare_run

    generated = make_run(target=None, max_attempts=2, generate_only=True)
    run_formula(generated, "Si")
    output = formula_paths(generated / "Si")[0].parent
    before = {p: p.read_bytes() for p in (output / "Si").rglob("*.cell")}
    root = prepare_run(
        tmp_path / "replay",
        RelaxationConfig("ase", "ase:fake"),
        RunOptions(num_structures=2),
        formulas=["Si"],
        input_candidates=output,
        output_dir=output,
        ap_executable=str(fake_ap[0]),
    )
    assert run_formula(root, "Si")["converged"] == 2
    assert [row["candidate_id"] for row in candidate_records(root / "Si")] == ["Si-1", "Si-2"]
    assert all(p.read_bytes() == data for p, data in before.items())


def test_cli_output_only_creates_task_root_control_directory(tmp_path, fake_ap):
    seed = tmp_path / "seed.cell"
    seed.write_text("#VARVOL=20\n")
    output = tmp_path / "L5"
    assert (
        cli.main(
            [
                "run",
                "--formula",
                "Si",
                "--output-dir",
                str(output),
                "--generate-only",
                "--num-structures",
                "1",
                "--seed-cell",
                str(seed),
                "--ap-executable",
                str(fake_ap[0]),
            ]
        )
        == 0
    )
    manifests = list((tmp_path / "runs").glob("*/run.json"))
    assert len(manifests) == 1
    assert read_run(manifests[0].parent)["spec"]["output_dir"] == str(output)
    assert (output / "Si/generation/Si-1.cell").is_file()
    assert cli.main(["resume", str(manifests[0].parent)]) == 0
    assert len(fake_ap[1].read_text().splitlines()) == 1
    assert (
        cli.main(
            [
                "run",
                "--formula",
                "Si",
                "--output-dir",
                str(output),
                "--generate-only",
                "--num-structures",
                "1",
                "--seed-cell",
                str(seed),
                "--ap-executable",
                str(fake_ap[0]),
            ]
        )
        == 1
    )
    assert len(list((tmp_path / "runs").glob("*/run.json"))) == 1


def test_two_prepared_searches_cannot_append_to_each_others_library(tmp_path, fake_ap):
    from cryoxplorer.relaxation.config import RelaxationConfig
    from cryoxplorer.workflow import RunOptions, prepare_run

    seed = tmp_path / "seed.cell"
    seed.write_text("#VARVOL=20\n")
    output = tmp_path / "shared"
    roots = [
        prepare_run(
            tmp_path / name,
            RelaxationConfig("ase", "ase:fake"),
            RunOptions(num_structures=1),
            formulas=["Si"],
            seed_cell=seed,
            output_dir=output,
            ap_executable=str(fake_ap[0]),
            generate_only=True,
        )
        for name in ("first", "second")
    ]
    assert run_formula(roots[0], "Si")["status"] == "DONE"
    stopped = run_formula(roots[1], "Si")
    assert stopped["status"] == "FAILED" and "owns" in stopped["reason"]
    assert len(fake_ap[1].read_text().splitlines()) == 1


def old_store(tmp_path):
    root = tmp_path / "old"
    spec = {"mode": "search", "formulas": ["Si"], "relaxation": {"backend": "symmetrix"}}
    config_hash = hashlib.sha256(records.canonical(spec).encode()).hexdigest()
    records.write_json(
        root / "run.json",
        {"schema_version": 1, "kind": "workflow", "run_id": "old-run", "spec": spec, "config_hash": config_hash},
    )
    (root / ".locks").mkdir()
    (root / ".locks/Si.lock").touch()
    raw = root / "Si/candidates/c00000001.cell"
    raw.parent.mkdir(parents=True)
    raw.write_text("Si frozen initial")
    result = root / "Si/results/c00000001.res"
    result.parent.mkdir()
    result.write_text(
        "TITL c00000001 0 64 -1 0 0 1\nREM ML Relax converged True\nCELL 1 4 4 4 90 90 90\nSFAC Si\nSi 1 0 0 0 1\nEND\n"
    )
    records.write_json(
        result.with_suffix(".json"),
        {
            "schema_version": 1,
            "candidate_id": "c00000001",
            "attempt": 1,
            "status": "CONVERGED",
            "native_id": "Si-original-name",
            "input_sha256": records.digest(raw),
            "result_sha256": records.digest(result),
        },
    )
    return root


def test_migration_copies_native_names_without_changing_sources_or_recalculating(tmp_path):
    source = old_store(tmp_path)
    before = {p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()}
    output = tmp_path / "restored"
    root = restore_layout(source, output)
    assert root == output / ".workflow/old-run"
    assert (output / "Si/generation/Si-original-name.cell").read_text() == "Si frozen initial"
    assert (output / "Si/relax/symmetrix/old-run/Si-original-name.res").read_text().startswith("TITL Si-original-name ")
    assert select_lowest_energy_structures("Si", 1, root)[0].candidate_id == "Si-original-name"
    assert {p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()} == before
    with pytest.raises(ValueError, match="read-only"):
        run_formula(root, "Si")


def test_migration_rejects_corruption_and_does_not_publish_partial_output(tmp_path):
    source = old_store(tmp_path)
    (source / "Si/candidates/c00000001.cell").write_text("changed")
    output = tmp_path / "restored"
    with pytest.raises(ValueError, match="hash"):
        restore_layout(source, output)
    assert not output.exists()


@pytest.mark.parametrize("state", ["COMPLETED", "RUNNING", None])
def test_migration_checks_array_task_state_even_without_parent_job(tmp_path, monkeypatch, state):
    from cryoxplorer.slurm import scheduler

    source = old_store(tmp_path)
    records.write_json(source / "submissions/job.json", {"job_id": "100", "offset": 0, "indices": [0]})
    monkeypatch.setattr(scheduler, "query_jobs", lambda ids: scheduler.SchedulerQuery({"100_0": state}))
    output = tmp_path / "restored"
    if state == "COMPLETED":
        assert restore_layout(source, output).is_dir()
    else:
        with pytest.raises(ValueError, match="terminal"):
            restore_layout(source, output)
        assert not output.exists()


def test_resume_does_not_regenerate_corrupt_committed_input(make_run, fake_ap):
    root = make_run(target=None, max_attempts=1, generate_only=True)
    assert run_formula(root, "Si")["generated"] == 1
    directory = root / "Si"
    path = records.commit_path(directory, 1)
    row = json.loads(path.read_text())
    output, _ = records.formula_paths(directory)
    before, calls = path.read_bytes(), fake_ap[1].read_bytes()
    (output / row["input_path"]).write_bytes(b"corrupt committed input")
    with pytest.raises(ValueError, match="hash mismatch"):
        run_formula(root, "Si")
    assert path.read_bytes() == before and fake_ap[1].read_bytes() == calls


def test_old_run_is_rejected_without_writes(make_run):
    root = make_run(target=None, max_attempts=1, generate_only=True)
    path = root / "run.json"
    manifest = json.loads(path.read_text())
    manifest["schema_version"] = 2
    records.write_json(path, manifest)
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    with pytest.raises(ValueError, match="create a new run"):
        run_formula(root, "Si")
    assert before == {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_old_double_copy_intent_is_rejected_unchanged(result_store, tmp_path):
    directory = result_store() / "Si"
    raw = tmp_path / "native.cell"
    raw.write_bytes(b"frozen input")
    digest = records.digest(raw)
    pending = directory / "records/.a00000001.json.pending"
    records.write_json(
        pending,
        {
            "candidate_id": "native",
            "status": "GENERATED",
            "artifacts": {"generation/native.cell": digest, "generation-orig/native-orig.cell": digest},
        },
    )
    before = pending.read_bytes()
    with pytest.raises(ValueError, match="durable intent"):
        records.commit_candidate(directory, 1, "GENERATED", raw=raw)
    assert pending.read_bytes() == before
    output, _ = formula_paths(directory)
    assert not (output / "generation").exists()
    assert not (output / "generation-orig").exists()
    assert not records.commit_path(directory, 1).exists()


def test_new_search_rejects_historical_output_without_touching_it(make_run, tmp_path):
    from cryoxplorer.relaxation.config import RelaxationConfig
    from cryoxplorer.workflow import RunOptions, prepare_run

    root = make_run(target=None, max_attempts=1, generate_only=True)
    output = Path(read_run(root)["spec"]["output_dir"])
    historical = output / "Si"
    (historical / "generation-orig").mkdir(parents=True)
    (historical / "generation-orig/old-orig.cell").write_bytes(b"historical structure")
    before = {p: p.read_bytes() for p in historical.rglob("*") if p.is_file()}
    destination = tmp_path / "new-control"
    with pytest.raises(FileExistsError, match="already exists"):
        prepare_run(
            destination,
            RelaxationConfig("ase", "ase:fake"),
            RunOptions(num_structures=1),
            formulas=["Si"],
            output_dir=output,
            ap_executable=read_run(root)["spec"]["ap_executable"],
        )
    assert before == {p: p.read_bytes() for p in historical.rglob("*") if p.is_file()}
    assert not destination.exists()


def test_single_input_intent_recovers_before_publication(result_store, tmp_path, monkeypatch):
    directory = result_store() / "Si"
    raw = tmp_path / "native.cell"
    raw.write_bytes(b"frozen input")
    original = commit_store.atomic_bytes

    def interrupted(path, data):
        if path.name == "native.cell":
            raise RuntimeError("before input publication")
        original(path, data)

    monkeypatch.setattr(commit_store, "atomic_bytes", interrupted)
    with pytest.raises(RuntimeError, match="before input"):
        records.commit_candidate(directory, 1, "GENERATED", raw=raw)
    pending = directory / "records/.a00000001.json.pending"
    assert json.loads(pending.read_text())["artifacts"] == {"generation/native.cell": records.digest(raw)}
    monkeypatch.setattr(commit_store, "atomic_bytes", original)
    row = records.commit_candidate(directory, 1, "GENERATED", raw=raw)
    records.validate_commit(directory, row)
    assert not pending.exists()
