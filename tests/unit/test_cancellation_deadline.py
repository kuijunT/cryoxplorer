"""Cancellation deadline regressions using a virtual clock, no delays or subprocesses."""

import signal
import subprocess

import pytest

from cryoxplorer.execution import execute_local


@pytest.mark.parametrize("cleanup_finishes", [True, False])
def test_cancel_during_running_wait_honors_full_deadline(make_run, monkeypatch, cleanup_finishes):
    import time

    from cryoxplorer.progress import ProgressDisplay

    root = make_run(target=1)
    handlers, signals, waits = {}, [], []
    clock = [99.25]
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(signal, "signal", lambda signum, handler: handlers.setdefault(signum, handler))
    monkeypatch.setattr(ProgressDisplay, "update", lambda *args, **kwargs: None)

    class Worker:
        pid = 900001
        returncode = None

        def poll(self):
            return self.returncode

        def wait(self, timeout=None):
            waits.append(timeout)
            if len(waits) == 1:
                assert timeout == 1
                # SIGTERM arrives while the pre-cancellation one-second wait is outstanding.
                clock[0] += 0.75
                handlers[signal.SIGTERM]()
                clock[0] += 0.25
                raise subprocess.TimeoutExpired("p0-fake-worker", timeout)
            if self.returncode is None:
                if cleanup_finishes:
                    clock[0] += 2
                    self.returncode = 130
                else:
                    clock[0] += timeout
                    raise subprocess.TimeoutExpired("p0-fake-worker", timeout)
            return self.returncode

    worker = Worker()
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: worker)

    def killpg(pid, signum):
        assert pid == worker.pid
        signals.append((signum, clock[0]))
        if signum == signal.SIGKILL:
            worker.returncode = -signal.SIGKILL

    monkeypatch.setattr("os.killpg", killpg)
    with pytest.raises(KeyboardInterrupt):
        execute_local(root, no_progress=True)
    assert signals[0] == (signal.SIGTERM, 100.0)
    if cleanup_finishes:
        assert signals == [(signal.SIGTERM, 100.0)]
        assert worker.returncode == 130
    else:
        assert signals == [(signal.SIGTERM, 100.0), (signal.SIGKILL, 115.0)]
        assert worker.returncode == -signal.SIGKILL


def test_cancel_allows_ap_supervisor_to_escalate_and_save_stop(tmp_path, fake_ap, make_run, monkeypatch):
    """Real fake-AP process ignores TERM; its supervisor must get its existing 5s grace."""
    import json
    import os
    import sys
    import time

    from cryoxplorer.records import cached_progress

    executable, calls = fake_ap
    script = executable.read_text().replace("import json, os, sys, time", "import json, os, sys, time, signal")
    script = script.replace(
        "if mode == 'interrupt' and attempt == 2:",
        "if mode == 'interrupt' and attempt == 2:\n        signal.signal(signal.SIGTERM, signal.SIG_IGN)",
    )
    executable.write_text(script)  # Before prepare_run freezes the launcher hash.
    root = make_run(target=3)
    marker = tmp_path / "ap-ready"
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
        saved = json.loads((root / "local-execution.json").read_text())
        assert saved["results"][0]["returncode"] == 130
        assert cached_progress(root / "Si")["status"] == "STOPPED"
        assert cached_progress(root / "Si")["converged"] == 1
        for row in map(json.loads, calls.read_text().splitlines()):
            with pytest.raises(ProcessLookupError):
                os.kill(row["pid"], 0)
    finally:
        # Failure-only safety net is after every cleanup assertion, so it cannot mask a leaked AP.
        if process.poll() is None:
            process.kill()
            process.wait()
        if calls.exists():
            for row in map(json.loads, calls.read_text().splitlines()):
                try:
                    os.killpg(row["pid"], signal.SIGKILL)
                except ProcessLookupError:
                    pass
