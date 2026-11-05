import json
import os
import subprocess

import pytest

from cryoxplorer.records import checkpoint, progress
from cryoxplorer.slurm.execution import SlurmOptions, submit
from cryoxplorer.slurm.scheduler import SchedulerQuery
import cryoxplorer.slurm.execution as execution
import cryoxplorer.slurm.status as status_module


def test_array_batches_share_worker_and_bound_total_concurrency(make_run, monkeypatch):
    root = make_run(formulas=["Si", "Ge"], target=1)
    monkeypatch.setattr(status_module, "query_jobs", lambda *args: SchedulerQuery({}))
    submitted = []
    monkeypatch.setattr(execution, "submit_job", lambda command: submitted.append(command) or str(100 + len(submitted)))
    commands = submit(root, workers=2, options=SlurmOptions(array_batch_size=1, exclude="cn07"))
    assert len(commands) == 2
    assert "--array=0%2" in commands[0] and "--exclude=cn07" in commands[0]
    assert "--dependency=afterany:101" in commands[1]
    assert "cryoxplorer.worker" in (root / "worker.sbatch").read_text()
    assert "--phase" not in (root / "worker.sbatch").read_text()
    assert len(list((root / "submissions").glob("*.json"))) == 2


def test_submitted_script_executes_the_same_formula_worker(make_run, monkeypatch):
    root = make_run(target=1)
    monkeypatch.setattr(status_module, "query_jobs", lambda *args: SchedulerQuery({}))
    monkeypatch.setattr(execution, "submit_job", lambda command: "101")
    submit(root)
    result = subprocess.run(["bash", str(root / "worker.sbatch"), str(root), "0"],
                            env={**os.environ, "SLURM_ARRAY_TASK_ID": "0", "SLURM_ARRAY_JOB_ID": "101"},
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert progress(root / "Si")["converged"] == 1
    assert status_module.status(root)["tasks"][0]["status"] == "DONE"


def test_unknown_jobs_block_duplicate_submission(make_run, monkeypatch):
    root = make_run(target=1)
    monkeypatch.setattr(status_module, "query_jobs", lambda *args: SchedulerQuery({}))
    monkeypatch.setattr(execution, "submit_job", lambda command: "101")
    submit(root)
    with pytest.raises(RuntimeError, match="unknown"):
        submit(root)


def test_completed_scheduler_job_does_not_satisfy_success_target(make_run, monkeypatch):
    root = make_run(target=2)
    monkeypatch.setattr(status_module, "query_jobs", lambda *args: SchedulerQuery({"101_0": "COMPLETED"}))
    monkeypatch.setattr(execution, "submit_job", lambda command: "101")
    submit(root)
    row = status_module.status(root)["tasks"][0]
    assert row["status"] == "STOPPED" and row["converged"] == 0


def test_dry_run_does_not_submit_or_write_scheduler_artifacts(make_run, monkeypatch):
    root = make_run(target=1)
    monkeypatch.setattr(status_module, "query_jobs", lambda *args: SchedulerQuery({}))
    def forbidden(*args):
        raise AssertionError("Cannot submit during dry-run")
    monkeypatch.setattr(execution, "submit_job", forbidden)
    commands = submit(root, dry_run=True)
    assert len(commands) == 1
    assert not (root / "submissions").exists() and not (root / "worker.sbatch").exists()


def test_scheduler_retry_limit_is_bounded(make_run, monkeypatch):
    root = make_run(target=1)
    monkeypatch.setattr(status_module, "query_jobs", lambda *args: SchedulerQuery({"101_0": "FAILED"}))
    monkeypatch.setattr(execution, "submit_job", lambda command: "101")
    for _ in range(3):
        submit(root, options=SlurmOptions(max_retries=2))
    with pytest.raises(RuntimeError, match="Retry limit"):
        submit(root, options=SlurmOptions(max_retries=2))
