"""Exercise early native feedback, teardown and opt-in performance checks."""

import json
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from cryox_client import launcher
from desktop import _cryox_splash, windows_entry
from scripts import verify_workbench


@pytest.mark.parametrize("result", ["shown", "error", "early-close"])
def test_splash_lifetime(monkeypatch, result):
    stopped = threading.Event()

    def start(stop, notify):
        thread = threading.Thread(target=lambda: stop.wait(5) and stopped.set())
        thread.start()
        return thread

    def main(args, *, desktop_ready, desktop_event):
        assert args == ["--desktop"]
        assert not stopped.is_set()
        if result == "error":
            raise RuntimeError("startup failed")
        if result == "shown":
            desktop_event("shown")
            assert stopped.wait(1)

    monkeypatch.setattr(windows_entry, "_start_splash", start)
    monkeypatch.setattr(launcher, "main", main)
    if result == "error":
        with pytest.raises(RuntimeError, match="startup failed"):
            windows_entry._run(False, False)
    else:
        assert windows_entry._run(False, False) == 0
    assert stopped.is_set()


def test_splash_is_optional(monkeypatch):
    monkeypatch.setattr(windows_entry, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setitem(sys.modules, "_cryox_splash", None)
    events = []
    assert windows_entry._start_splash(threading.Event(), events.append) is None
    assert events == ["splash_failed"]


@pytest.mark.parametrize("options", [[], ["--self-test"], ["--self-test", "--timings"]])
def test_entry_limits_demo_and_timing_output_to_self_tests(monkeypatch, options):
    """Normal startup must never click controls or expose session details in a report."""
    events = SimpleNamespace(loaded=threading.Event(), request_sent=threading.Event(), closed=threading.Event())
    events.loaded.set()
    events.request_sent.set()
    window = SimpleNamespace(events=events, run_js=Mock(side_effect=[1, 2]), destroy=events.closed.set)
    folders = []

    def main(args, *, desktop_ready, desktop_event):
        assert args[0] == "--desktop"
        if options:
            assert args[1] == "--data-dir"
            folders.append(Path(args[2]))
        else:
            assert args == ["--desktop"]
        desktop_event("shown")
        desktop_ready(window)

    monkeypatch.setattr(launcher, "main", main)
    monkeypatch.setattr(windows_entry, "_start_splash", lambda stop, notify: None)
    monkeypatch.setattr(windows_entry, "sys", SimpleNamespace(argv=["CryoXplorer.exe", *options]))
    with tempfile.TemporaryDirectory(prefix="cryox-desktop-") as cwd, monkeypatch.context() as context:
        context.chdir(cwd)
        assert windows_entry.run() == 0
        assert events.closed.is_set() == bool(options)
        assert window.run_js.call_count == (2 if options else 0)
        if "--timings" in options:
            assert folders == [Path.cwd() / "demo"]
            marks = json.loads(Path("startup.json").read_text(encoding="ascii"))
            assert marks["shown"] <= marks["webview_request"] <= marks["page_loaded"] <= marks["interactive"]
            assert all(isinstance(value, int) for value in marks.values())
        else:
            assert not list(Path.cwd().iterdir())
            assert all(not folder.exists() for folder in folders)


def test_entry_rejects_timing_output_outside_temporary_profile(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(windows_entry, "sys", SimpleNamespace(argv=["CryoXplorer.exe", "--self-test", "--timings"]))
    monkeypatch.setattr(windows_entry, "_start_splash", lambda stop, notify: None)
    monkeypatch.setattr(launcher, "main", lambda *a, **kw: pytest.fail("Started with an unsafe data path"))
    assert windows_entry.run() == 1
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("closed", [False, True])
def test_navigation_timeout_and_user_close(monkeypatch, closed):
    clock = iter([0, 31])
    monkeypatch.setattr(windows_entry, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    events = SimpleNamespace(loaded=threading.Event(), closed=threading.Event())
    window = SimpleNamespace(events=events, destroy=Mock())

    def main(args, *, desktop_ready, desktop_event):
        desktop_ready(window)

    if closed:
        events.closed.set()
        assert windows_entry._launch(main, lambda stage: None) == 0
        window.destroy.assert_not_called()
    else:
        with pytest.raises(TimeoutError):
            windows_entry._launch(main, lambda stage: None)
        window.destroy.assert_called_once()


@pytest.mark.parametrize("chinese", [True, False])
def test_splash_dpi_icon_and_cleanup(chinese):
    """Stub only the OS calls and inspect the actual painting and release sequence."""
    stop = threading.Event()
    user, gdi = Mock(), Mock()
    handle = 2**35 + 3
    user.CreateWindowExW.return_value = handle
    user.GetSystemMetrics.side_effect = [1920, 1080]
    user.PeekMessageW.return_value = 0
    gdi.GetDeviceCaps.return_value = 144

    def notify(stage):
        assert stage == "splash_shown"
        assert gdi.BitBlt.called and gdi.GdiFlush.called
        stop.set()

    _cryox_splash._show(stop, notify, user, gdi, chinese)
    assert stop.is_set()
    x, y, width, height = user.CreateWindowExW.call_args.args[4:8]
    assert (x * 2 + width, y * 2 + height) == (1920, 1080)
    assert width == 516 and height == 330
    assert user.LoadImageW.call_args.args[1].endswith("crystal.ico")
    assert [call.args[1] for call in user.DrawTextW.call_args_list] == [
        "CryoXplorer",
        "正在启动工作台…" if chinese else "Starting workbench…",
    ]
    user.DestroyWindow.assert_called_once_with(handle)
    user.DestroyIcon.assert_called_once()
    gdi.DeleteDC.assert_called_once()
    assert gdi.DeleteObject.call_count == 3


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 window and GDI")
def test_native_splash():
    shown = threading.Event()
    stop = threading.Event()
    events = []

    def notify(stage):
        events.append(stage)
        shown.set()

    thread = threading.Thread(target=_cryox_splash.show, args=(stop, notify), daemon=True)
    thread.start()
    try:
        assert shown.wait(10)
    finally:
        stop.set()
        thread.join(5)
    assert not thread.is_alive()
    assert events == ["splash_shown", "splash_closed"]


@pytest.fixture
def startup_times():
    """Synthetic Windows performance counter readings in nanoseconds."""
    marks = dict(
        entry=30,
        splash_shown=60,
        launcher_imported=80,
        backend_start=90,
        webview_import=93,
        webview_imported=140,
        backend_imported=400,
        app_created=450,
        quick_check_ns=10,
        server_ready=460,
        webview_start=150,
        renderer_initialized=500,
        before_show=530,
        shown=540,
        splash_closed=546,
        webview_request=600,
        navigation_complete=620,
        page_loaded=650,
        interactive=720,
    )
    return {key: value * 1_000_000 for key, value in marks.items()}


def test_profile_separates_overlapping_stages_and_rejects_late_splash(startup_times):
    times = startup_times
    metrics = verify_workbench._startup_metrics(5_000_000, times)
    assert metrics["splash"] == 55 and metrics["interactive"] == 715
    assert metrics["api_import"] == 310 and metrics["dotnet_renderer"] == 350
    assert metrics["quick_check"] == 10 and metrics["splash_dismissal"] == 6
    with pytest.raises(RuntimeError, match="splash"):
        verify_workbench._startup_metrics(0, {**times, "splash_shown": times["page_loaded"]})
    with pytest.raises(RuntimeError, match="renderer"):
        verify_workbench._startup_metrics(0, {**times, "server_ready": times["page_loaded"]})


def test_startup_comparison_uses_disposable_profiles(tmp_path, monkeypatch, capsys, startup_times):
    """Exercise the external timer without launching a Windows process on the test host."""
    cache = Path("_runtime/__pycache__/_cryox_splash.cpython-314.pyc")
    (tmp_path / cache).parent.mkdir(parents=True)
    (tmp_path / cache).touch()
    (tmp_path / "CryoXplorer.exe").touch()
    (tmp_path / "private.txt").touch()
    profiles = []

    def launch(command, cwd):
        folder = Path(command[0]).parent
        assert command[1:] == ["--self-test", "--timings"]
        assert (folder / cache).exists() == (folder == tmp_path)
        assert (folder / "private.txt").exists() == (folder == tmp_path)
        profiles.append(Path(cwd))
        with (Path(cwd) / "startup.json").open("x") as output:
            json.dump(startup_times, output)
        child = MagicMock()
        child.__enter__.return_value.wait.return_value = 0
        return child

    clock = iter([0, 8_000_000] * 6)
    monkeypatch.setattr(verify_workbench, "time", SimpleNamespace(perf_counter_ns=lambda: next(clock)))
    monkeypatch.setattr(verify_workbench.subprocess, "Popen", launch)
    large_demo = Mock()
    monkeypatch.setattr(verify_workbench, "_large_demo", large_demo)
    verify_workbench._compare_startup(tmp_path)
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [r["build"] for r in records] == ["precompiled"] * 3 + ["source"] * 3
    assert [r["scenario"] for r in records] == ["first", "repeat", "large"] * 2
    assert all(r["ms"]["exe_spawn"] == 8 and not r["above_target"] for r in records)
    assert profiles == [profiles[0]] * 3 + [profiles[3]] * 3 and profiles[0] != profiles[3]
    assert [call.args[0] for call in large_demo.call_args_list] == [profiles[i] / "demo/cache.sqlite3" for i in (0, 3)]
    assert all(not path.exists() for path in profiles)
    assert (tmp_path / cache).exists()
