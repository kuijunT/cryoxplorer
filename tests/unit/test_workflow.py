import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from cryoxplorer.records import artifact_path, candidate_records, formula_paths, progress, read_run
from cryoxplorer.workflow import RunOptions, run_formula


def test_only_converged_results_increase_progress(make_run, fake_ap, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "alternate")
    root = make_run(target=3)
    result = run_formula(root, "Si")
    assert (result["status"], result["converged"], result["attempted"], result["failed"]) == ("DONE", 3, 6, 3)
    calls = [json.loads(line) for line in fake_ap[1].read_text().splitlines()]
    assert len({row["pid"] for row in calls}) == 6
    assert {row["operation"] for row in calls} == {"search"}
    assert len(list((formula_paths(root / "Si")[0] / "generation").glob("*.cell"))) == 6
    assert not list(formula_paths(root / "Si")[1].glob("*.extxyz"))
    assert not (root / "Si/.work").exists()


def test_chunk_target_is_exact_and_completed_resume_does_not_compute(make_run, fake_ap):
    root = make_run(target=5, chunk=3)
    assert run_formula(root, "Si")["converged"] == 5
    before = fake_ap[1].read_bytes()
    assert run_formula(root, "Si")["status"] == "DONE"
    assert fake_ap[1].read_bytes() == before
    assert [len(json.loads(line)["attempts"]) for line in before.splitlines()] == [3, 2]


def test_attempt_budget_is_not_success(make_run, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "never")
    root = make_run(target=2, max_attempts=3)
    result = run_formula(root, "Si")
    assert (result["status"], result["reason"], result["converged"], result["attempted"]) == (
        "STOPPED", "attempt_budget", 0, 3
    )


def test_missing_output_is_not_counted(make_run, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "missing")
    root = make_run(target=2)
    result = run_formula(root, "Si")
    assert result["converged"] == 2 and result["attempted"] == 3
    assert candidate_records(root / "Si")[1]["status"] == "INVALID"


def test_candidate_exception_does_not_stop_other_candidates(make_run, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "candidate_error")
    root = make_run(target=1)
    result = run_formula(root, "Si")
    assert result["status"] == "DONE" and result["attempted"] == 2


@pytest.mark.parametrize("mode", ["environment", "crash", "opaque"])
def test_environment_failure_stops_and_explicit_resume_reuses_input(make_run, fake_ap, monkeypatch, mode):
    root = make_run(target=1)
    monkeypatch.setenv("FAKE_MODE", mode)
    assert run_formula(root, "Si")["status"] == "FAILED"
    assert progress(root / "Si")["attempted"] == 0
    monkeypatch.setenv("FAKE_MODE", "good")
    assert run_formula(root, "Si")["converged"] == 1
    calls = [json.loads(line) for line in fake_ap[1].read_text().splitlines()]
    assert [row["operation"] for row in calls] == ["search", "relax"]


def test_divergent_candidate_does_not_poison_later_candidates(make_run, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "diverge")
    root = make_run(target=1)
    result = run_formula(root, "Si")
    assert result["status"] == "DONE" and result["attempted"] == 2
    assert [r["status"] for r in candidate_records(root / "Si")] == ["INVALID", "CONVERGED"]


def test_time_budget_leaves_recoverable_inflight_candidate(make_run, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "slow")
    root = make_run(target=2, time_budget_seconds=0.3)
    result = run_formula(root, "Si")
    assert result["status"] == "STOPPED" and result["reason"] == "time_budget"
    assert result["converged"] == 0 and (root / "Si/.work").is_dir()


def test_timeout_before_generation_still_consumes_attempt_budget(make_run, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "slow_generation")
    root = make_run(target=1, max_attempts=2, candidate_timeout=0.15)
    result = run_formula(root, "Si")
    assert result["status"] == "STOPPED" and result["reason"] == "attempt_budget"
    assert result["attempted"] == result["failed"] == 2 and result["converged"] == 0


def test_sigterm_commits_completed_results_and_replays_unfinished_candidate(make_run, fake_ap, monkeypatch, tmp_path):
    root = make_run(target=3, chunk=3)
    marker = tmp_path / "ready"
    monkeypatch.setenv("FAKE_MODE", "interrupt")
    monkeypatch.setenv("FAKE_MARKER", str(marker))
    process = subprocess.Popen([sys.executable, "-m", "cryoxplorer.worker", str(root), "--index", "0"],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        deadline = time.monotonic() + 10
        while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert marker.exists()
        process.send_signal(signal.SIGTERM)
        output, _ = process.communicate(timeout=10)
        assert process.returncode == 130, output
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    assert progress(root / "Si")["converged"] == 1
    preserved = artifact_path(root / "Si", candidate_records(root / "Si")[0]["result_path"]).read_bytes()
    monkeypatch.setenv("FAKE_MODE", "good")
    assert run_formula(root, "Si")["converged"] == 3
    assert artifact_path(root / "Si", candidate_records(root / "Si")[0]["result_path"]).read_bytes() == preserved
    calls = [json.loads(line) for line in fake_ap[1].read_text().splitlines()]
    assert calls[-1]["operation"] == "relax" and calls[-1]["attempts"] == [2, 3]


def test_progress_cache_is_rebuilt_and_result_tampering_is_rejected(make_run):
    root = make_run(target=1)
    assert run_formula(root, "Si")["status"] == "DONE"
    (root / "Si/progress.json").write_text("corrupt")
    assert run_formula(root, "Si")["converged"] == 1
    artifact_path(root / "Si", candidate_records(root / "Si")[0]["result_path"]).write_text("corrupt")
    with pytest.raises(ValueError, match="hash"):
        run_formula(root, "Si")


def test_seed_and_model_changes_are_rejected(make_run):
    root = make_run(target=1)
    model = Path(next(iter(read_run(root)["spec"]["model_hashes"])))
    model.write_bytes(b"changed")
    result = run_formula(root, "Si")
    assert result["status"] == "FAILED" and "Model changed" in result["reason"]


def test_generate_only_and_replay_share_one_worker_loop(make_run, fake_ap):
    generated = make_run(target=None, max_attempts=3, generate_only=True)
    assert run_formula(generated, "Si")["generated"] == 3
    replay = make_run(target=None, input_candidates=generated)
    result = run_formula(replay, "Si")
    assert result["status"] == "DONE" and result["reason"] == "inputs_exhausted"
    assert result["converged"] == 3


def test_modified_replay_input_is_rejected_without_a_broken_recovery_workspace(make_run):
    generated = make_run(target=None, max_attempts=1, generate_only=True)
    assert run_formula(generated, "Si")["generated"] == 1
    replay = make_run(target=None, input_candidates=generated)
    original = formula_paths(generated / "Si")[0] / "generation/Si-1.cell"
    original.write_text("changed after freezing")
    result = run_formula(replay, "Si")
    assert result["status"] == "FAILED" and "hash" in result["reason"]
    assert not (replay / "Si/.work").exists()


def test_formula_lock_prevents_a_second_writer(make_run):
    from cryoxplorer.locking import file_lock

    root = make_run(target=1)
    with file_lock(root / ".locks/Si.lock"):
        with pytest.raises(RuntimeError, match="任务锁"):
            run_formula(root, "Si")


def test_canonical_formula_preserves_multidigit_stoichiometry():
    from cryoxplorer.inputs import read_inputs

    formulas, _, _ = read_inputs(["Ca(CdP)12", "CaCd12P12"])
    assert formulas == ["CaCd12P12"]


@pytest.mark.parametrize("kwargs", [{"num_structures": 0}, {"num_structures": False},
                                   {"chunk_size": -1}, {"candidate_timeout": float("nan")}])
def test_invalid_run_limits(kwargs):
    with pytest.raises(ValueError):
        RunOptions(**kwargs)
