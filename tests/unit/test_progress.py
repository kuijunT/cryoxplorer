import io
import errno
import fcntl
import signal
import subprocess
import sys

import pytest
from rich.console import Console

from cryoxplorer import cli
from cryoxplorer.progress import ProgressDisplay, progress_totals, watch_status
from cryoxplorer.records import write_json
from cryoxplorer.slurm import scheduler
from cryoxplorer.slurm.status import status


def spec(mode="generate", target=None):
    return {"mode": mode, "formulas": ["Si", "Ge"], "max_attempts": 1000, "target_successes": target}


def row(formula="Si", status="RUNNING", **counts):
    return {"formula": formula, "status": status, "attempted": 0, "generated": 0, "converged": 0,
            "failed": 0, **counts}


def test_generation_attempts_failures_and_formula_completion_are_distinct():
    output = io.StringIO()
    console = Console(file=output, force_terminal=True, width=100)
    with ProgressDisplay(spec(), console=console) as display:
        display.update([row(attempted=1000, generated=999, failed=1, status="DONE"),
                        row("Ge", attempted=10, generated=10, status="FAILED")], final=True)
        assert len(display.bars.tasks) == 2
        assert display.bars.tasks[0].completed == 1
        assert display.bars.tasks[1].completed == 1010
        assert display.bars.tasks[1].total == 2000
        assert "已生成 1009" in display.summary and "异常 1" in display.summary
    assert "公式完成" in output.getvalue()


def test_success_target_uses_convergence_not_attempts_or_worker_exit():
    with ProgressDisplay(spec("search", 500), enabled=False) as display:
        display.update([row(attempted=800, converged=400, failed=400, status="STOPPED"), row("Ge")])
        assert display.key == "converged"
        assert display.bars.tasks[0].completed == 0
        assert display.bars.tasks[1].completed == 400
        assert display.bars.tasks[1].total == 1000
        # The rotating running formula shows attempts, not the generation-only counter.
        display.update([row(attempted=800, converged=400, failed=400), row("Ge", status="PENDING")])
        assert "已尝试 800" in display.detail


def test_replay_total_stops_at_frozen_input_count():
    config = dict(spec("replay"), libraries={"Si": [{}] * 3, "Ge": [{}] * 2000})
    assert progress_totals(config) == {"Si": 3, "Ge": 1000}


def test_plain_output_is_throttled_and_resume_does_not_count_old_work_as_speed():
    timestamp = [0]
    output = io.StringIO()
    console = Console(file=output, force_terminal=False)
    with ProgressDisplay(spec(), console=console, clock=lambda: timestamp[0]) as display:
        display.update([row(attempted=500), row("Ge")])
        assert "速度 0.00" in display.summary
        timestamp[0] = 5
        display.update([row(attempted=510), row("Ge")])
        assert "速度 2.00" in display.summary
        assert "Ge" in display.detail
        assert len(output.getvalue().splitlines()) == 1
        timestamp[0] = 30
        display.update([row(attempted=520), row("Ge")])
        display.update([row(attempted=520), row("Ge")], final=True)
    text = output.getvalue()
    assert len(text.splitlines()) == 3
    assert "\x1b" not in text


def test_no_progress_emits_nothing():
    output = io.StringIO()
    with ProgressDisplay(spec(), enabled=False, console=Console(file=output)) as display:
        display.update([row(), row("Ge")], final=True)
    assert output.getvalue() == ""


def test_watch_interrupt_only_exits_observer_and_never_changes_run(make_run, monkeypatch):
    root = make_run(target=1)
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}

    def interrupt(_):
        raise KeyboardInterrupt

    monkeypatch.setattr("cryoxplorer.progress.time.sleep", interrupt)
    assert watch_status(root, no_progress=True) == 130
    after = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert after == before


def test_watch_finishes_and_reports_failed_formula_without_running_worker(make_run):
    root = make_run(target=1)
    write_json(root / "Si/progress.json", {"status": "FAILED", "converged": 0, "attempted": 1})
    assert cli.main(["status", str(root), "--watch", "--no-progress"]) == 1
    write_json(root / "Si/progress.json", {"status": "DONE", "converged": 1, "attempted": 1})
    assert cli.main(["status", str(root), "--watch", "--no-progress"]) == 0


def test_watch_and_json_are_mutually_exclusive(tmp_path):
    with pytest.raises(SystemExit) as error:
        cli.main(["status", str(tmp_path), "--watch", "--json"])
    assert error.value.code == 2


def test_scheduler_polling_is_cached_but_formula_snapshots_stay_live(make_run, monkeypatch):
    root = make_run(target=1)
    calls = []
    timestamp = [0]
    monkeypatch.setattr("cryoxplorer.slurm.status.time.monotonic", lambda: timestamp[0])
    monkeypatch.setattr("cryoxplorer.slurm.status.query_jobs",
                        lambda *args: calls.append(args) or scheduler.SchedulerQuery({"100_0": "PENDING"}))
    write_json(root / "submissions/job.json", {"job_id": "100", "sequence": 0, "indices": [0], "offset": 0})
    cache = {}
    assert status(root, scheduler_cache=cache)["tasks"][0]["status"] == "PENDING"
    timestamp[0] = 1
    write_json(root / "Si/progress.json", {"status": "DONE", "converged": 1})
    assert status(root, scheduler_cache=cache)["tasks"][0]["status"] == "DONE"
    assert len(calls) == 1
    timestamp[0] = 10
    status(root, scheduler_cache=cache)
    assert len(calls) == 2


def test_status_probes_worker_lock_with_read_lock_for_nfs(make_run, monkeypatch):
    root = make_run(target=1)
    (root / ".locks").mkdir()
    (root / ".locks/Si.lock").touch()
    original = fcntl.flock

    def nfs_probe(fd, flags):
        if flags & fcntl.LOCK_EX:
            raise OSError(errno.EBADF, "NFS exclusive lock requires a writable handle")
        return original(fd, flags)

    monkeypatch.setattr(fcntl, "flock", nfs_probe)
    assert status(root)["tasks"][0]["status"] == "PENDING"


def test_sigint_to_watch_does_not_launch_or_signal_any_worker(make_run, fake_ap):
    root = make_run(target=1)
    process = subprocess.Popen([sys.executable, "-m", "cryoxplorer", "status", str(root), "--watch"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        # The plain initial summary confirms the observer has entered its monitoring loop.
        import select

        ready, _, _ = select.select([process.stdout], [], [], 10)
        assert ready
        assert "公式完成" in process.stdout.readline()
        process.send_signal(signal.SIGINT)
        output, error = process.communicate(timeout=10)
        assert process.returncode == 130, (output, error)
        assert not fake_ap[1].exists()
        assert not (root / "Si/progress.json").exists()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
