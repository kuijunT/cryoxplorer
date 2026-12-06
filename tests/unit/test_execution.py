import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import get_type_hints

import pytest

from cryoxplorer.execution import execute_local
from cryoxplorer.records import cached_progress, candidate_records


def test_local_executor_type_hints_resolve():
    assert get_type_hints(execute_local)["root"] is Path


def test_local_workers_keep_disjoint_cpu_slots_across_process_restarts(make_run, fake_ap):
    if len(os.sched_getaffinity(0)) < 2:
        pytest.skip("Requires two permitted CPUs")
    root = make_run(target=2, formulas=["Si", "Ge"])
    assert execute_local(root, workers=2)
    records = [json.loads(line) for line in fake_ap[1].read_text().splitlines()]
    assert len({r["pid"] for r in records}) == 4
    affinities = {formula: {tuple(r["cpus"]) for r in records if r["formula"] == formula} for formula in ["Si", "Ge"]}
    assert all(len(values) == 1 for values in affinities.values())
    assert affinities["Si"].isdisjoint(affinities["Ge"])
    assert all(cached_progress(root / formula)["converged"] == 2 for formula in affinities)
    assert execute_local(root, workers=2)
    assert len(fake_ap[1].read_text().splitlines()) == 4


def test_local_execution_does_not_trust_forged_done_cache(make_run):
    root = make_run(target=1)
    directory = root / "Si"
    directory.mkdir()
    (directory / "progress.json").write_text(json.dumps({"status": "DONE", "converged": 500}))
    assert execute_local(root)
    assert cached_progress(directory)["converged"] == 1


def test_local_executor_forwards_cancellation_and_reaps_ap_children(make_run, fake_ap, monkeypatch, tmp_path):
    root = make_run(target=3)
    marker = tmp_path / "ready"
    monkeypatch.setenv("FAKE_MODE", "interrupt")
    monkeypatch.setenv("FAKE_MARKER", str(marker))
    process = subprocess.Popen(
        [sys.executable, "-m", "cryoxplorer", "resume", str(root)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 15
        while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert marker.exists()
        process.send_signal(signal.SIGTERM)
        output, _ = process.communicate(timeout=20)
        assert process.returncode == 130, output
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    assert cached_progress(root / "Si")["status"] == "STOPPED"
    for line in fake_ap[1].read_text().splitlines():
        pid = json.loads(line)["pid"]
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)
    # Completed commits survive cancellation; only the unfinished input is replayed.
    commits = root / "Si/records"
    first_commit = (commits / "a00000001.json").read_bytes()
    rows = candidate_records(root / "Si")
    assert len(rows) == 1 and rows[0]["status"] == "CONVERGED"
    assert (root / "Si/.work").is_dir()
    monkeypatch.setenv("FAKE_MODE", "good")
    assert execute_local(root, no_progress=True)
    assert (commits / "a00000001.json").read_bytes() == first_commit
    assert [row["status"] for row in candidate_records(root / "Si")] == ["CONVERGED"] * 3
    calls = [json.loads(line) for line in fake_ap[1].read_text().splitlines()]
    assert sum(1 in call["attempts"] for call in calls) == 1
    assert [call["operation"] for call in calls] == ["search", "search", "relax", "search"]


def test_local_timeout_display_keeps_stopped_status(make_run, monkeypatch):
    import cryoxplorer.progress as progress_module

    root = make_run(target=None, max_attempts=2, max_running_time=0.2)
    monkeypatch.setenv("FAKE_MODE", "slow")
    observed = []
    original = progress_module.ProgressDisplay

    class Capture(original):
        def update(self, rows, **kwargs):
            observed.append([dict(row) for row in rows])
            return super().update(rows, **kwargs)

    monkeypatch.setattr(progress_module, "ProgressDisplay", Capture)
    assert not execute_local(root, no_progress=True)
    assert observed[-1][0]["status"] == "STOPPED"
    assert observed[-1][0]["reason"] == "time_budget"
