"""Windowed entry point for the Windows portable executable."""

import sys
import time

_ENTRY_NS = time.perf_counter_ns()


def _launch(main, notify, test_folder=None, *, profiling=False) -> int:
    """Watch the first navigation, exercising demo data only for the isolated self-test."""
    from threading import Event

    finished = Event()
    timed_out = Event()
    passed = Event()

    def inspect(window):
        deadline = time.monotonic() + 30
        milestones = [(window.events.loaded, "page_loaded")]
        if profiling:
            # Wait on the event only. Do not capture request headers or the URL.
            milestones.insert(0, (window.events.request_sent, "webview_request"))
        for event, name in milestones:
            while not event.wait(0.1):
                if finished.is_set() or window.events.closed.is_set():
                    return
                if time.monotonic() >= deadline:
                    timed_out.set()
                    window.destroy()
                    return
            notify(name)
        if test_folder is None:
            return
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and not window.events.closed.is_set():
                # Time the first usable control independently of seeding the demo.
                state = window.run_js(
                    "(() => {"
                    "if (location.hash) return 0;"
                    "const demo = document.querySelector('[data-test=welcome-demo]:not(:disabled)');"
                    "if (demo) { demo.click(); return 1; }"
                    "return document.querySelectorAll('.run-table tbody tr').length >= 5 ? 2 : 0;"
                    "})()"
                )
                if state:
                    notify("interactive")
                if state == 2:
                    passed.set()
                    return
                time.sleep(0.02)
        finally:
            if not window.events.closed.is_set():
                window.destroy()

    args = ["--desktop"]
    if test_folder is not None:
        args.extend(["--data-dir", str(test_folder)])
    try:
        main(args, desktop_ready=inspect, desktop_event=notify)
    finally:
        finished.set()
    if timed_out.is_set():
        raise TimeoutError("WebView2 did not load the local client.")
    return 0 if test_folder is None or passed.is_set() else 2


def _start_splash(stop, notify):
    """Start the optional native hint before importing any client packages."""
    if sys.platform != "win32":
        return None
    from threading import Thread

    try:
        from _cryox_splash import show
    except (ImportError, OSError):
        notify("splash_failed")
        return None

    thread = Thread(target=show, args=(stop, notify), name="cryox-splash", daemon=True)
    thread.start()
    return thread


def _run(checking, profiling):
    from threading import Event

    stop = Event()
    marks = {"entry": _ENTRY_NS}

    def notify(stage, value=None):
        if profiling:
            marks.setdefault(stage, time.perf_counter_ns() if value is None else value)
        if stage == "shown":
            stop.set()

    splash = _start_splash(stop, notify)
    try:
        from cryox_client.launcher import main

        notify("launcher_imported")
        if not checking:
            return _launch(main, notify)
        import tempfile

        if not profiling:
            with tempfile.TemporaryDirectory(prefix="CryoXplorer-check-") as folder:
                return _launch(main, notify, folder)

        # The verification script owns this disposable directory across launches.
        # No profile path, URL or asset override is accepted on the EXE command line.
        from pathlib import Path

        cwd = Path.cwd()
        if cwd.parent.resolve() != Path(tempfile.gettempdir()).resolve() or not cwd.name.startswith("cryox-desktop-"):
            raise ValueError("Expected the verifier's temporary directory.")
        result = _launch(main, notify, cwd / "demo", profiling=True)
    finally:
        stop.set()
        if splash is not None:
            splash.join(timeout=2)

    import json

    with (cwd / "startup.json").open("x", encoding="ascii") as output:
        json.dump(marks, output)
    return result


def run() -> int:
    """Always open the local desktop UI. Never accept a URL or custom web directory."""
    profiling = sys.argv[1:] == ["--self-test", "--timings"]
    checking = profiling or sys.argv[1:] == ["--self-test"]
    try:
        return _run(checking, profiling)
    except (Exception, SystemExit) as exc:
        # The GUI has no terminal. Do not expose internal URLs, paths or credentials in dialogs.
        if not checking and sys.platform == "win32":
            import ctypes

            message = (
                "无法启动 CryoXplorer 桌面窗口。\n"
                "请确认已完整解压，且已安装 Microsoft Edge WebView2 运行时和 .NET Framework 4.8。\n"
                "可使用同目录的 CryoXplorer-Browser.cmd 打开浏览器版。\n\n"
                "Unable to start the desktop window. Check the extracted files, WebView2 Runtime "
                "and .NET Framework 4.8. You can also run CryoXplorer-Browser.cmd.\n\n"
                f"{type(exc).__name__}"
            )
            ctypes.windll.user32.MessageBoxW(None, message, "CryoXplorer", 0x10)
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
