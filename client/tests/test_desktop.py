"""Exercise the real loopback app and the desktop lifecycle without a platform GUI."""

import json
import socket
import subprocess
import sys
import threading
import webbrowser
from http.client import HTTPConnection
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest
from cryox_client import launcher


class _Initialization:
    """Emulate pywebview's renderer veto before navigating to the private URL."""

    def __iadd__(self, handler):
        self.check = handler
        return self


def test_launcher_import_does_not_start_backend():
    """The GUI must be able to start before importing the application stack."""
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import cryox_client.launcher; "
            "assert not {'fastapi', 'uvicorn', 'cryox_client.api', 'cryox_client.settings', 'webview'} & sys.modules.keys()",
        ],
        check=True,
    )


@pytest.mark.parametrize("renderer", ["edgechromium", "mshtml", "startup-error"])
def test_native_window_api_and_shutdown(monkeypatch, tmp_path, renderer):
    static = tmp_path / "assets"
    static.mkdir()
    (static / "index.html").write_text("<title>CryoXplorer</title>")
    root = tmp_path / "用户 data"
    view = SimpleNamespace(settings={}, renderer=renderer)
    window = SimpleNamespace(
        events=SimpleNamespace(
            initialized=_Initialization(),
            before_show=_Initialization(),
            shown=_Initialization(),
            before_load=_Initialization(),
        )
    )
    visited = []
    stages = {}
    backend_import = threading.Event()
    initializing_gui = threading.Event()
    build_server = launcher._server

    def delayed_server(*args, **kwargs):
        assert threading.current_thread() is not threading.main_thread()
        backend_import.set()
        assert initializing_gui.wait(5)
        return build_server(*args, **kwargs)

    def observe(name, value=None):
        stages[name] = value

    def create_window(title, url, **options):
        assert title == "CryoXplorer" and options["maximized"]
        window.url = urlsplit(url)
        return window

    def start(**options):
        assert options["private_mode"] and options["gui"] == "edgechromium"
        assert threading.current_thread() is threading.main_thread()
        assert backend_import.wait(5)
        initializing_gui.set()
        if renderer == "startup-error":
            raise OSError("Renderer failed")
        if window.events.initialized.check(renderer):
            assert "server_ready" in stages
            window.events.before_show.check()
            window.events.shown.check()
            window.events.before_load.check()
            options["func"](*options["args"])

    def check_api(active):
        assert active is window
        assert window.url.hostname == "127.0.0.1"
        token = parse_qs(window.url.fragment)["session"][0]
        conn = HTTPConnection(window.url.hostname, window.url.port, timeout=10)

        def request(method, path, **kwargs):
            conn.request(method, path, **kwargs)
            response = conn.getresponse()
            return response.status, response.read()

        try:
            assert request("GET", "/") == (200, b"<title>CryoXplorer</title>")
            assert request("GET", "/api/v1/experiments")[0] == 401
            headers = {
                "Origin": f"http://{window.url.netloc}",
                "X-Cryox-Session": token,
                "X-Cryox-CSRF": "1",
                "Content-Type": "application/json",
            }
            status, body = request("POST", "/api/v1/environments/demo/check", body="{}", headers=headers)
            assert status == 200 and json.loads(body)["core"] == "DEMO"
            status, body = request("GET", "/api/v1/experiments", headers=headers)
            assert status == 200 and len(json.loads(body)) == 5
            assert request("POST", "/api/v1/experiments/validate", body="{}", headers=headers)[0] == 422
            visited.append(True)
        finally:
            conn.close()

    view.create_window = create_window
    view.start = start
    monkeypatch.setattr(launcher, "_server", delayed_server)
    monkeypatch.setitem(sys.modules, "webview", view)
    monkeypatch.setattr(launcher, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(webbrowser, "open", lambda url: pytest.fail("Opened a browser"))
    args = ["--desktop", "--data-dir", str(root), "--static", str(static)]
    if renderer == "edgechromium":
        launcher.main(args, desktop_ready=check_api, desktop_event=observe)
        assert visited == [True]
        assert stages["quick_check_ns"] >= 0
        assert list(stages).index("renderer_initialized") < list(stages).index("shown")
        assert list(stages).index("server_ready") < list(stages).index("shown")
    else:
        with pytest.raises(OSError if renderer == "startup-error" else RuntimeError):
            launcher.main(args, desktop_ready=check_api, desktop_event=observe)
        assert not visited
        assert "shown" not in stages
    assert not any(thread.name == "cryox-api" for thread in threading.enumerate())
    with socket.socket() as sock:
        sock.settimeout(2)
        assert sock.connect_ex(("127.0.0.1", window.url.port)) != 0
    token = parse_qs(window.url.fragment)["session"][0]
    # Diagnostics create their first file only on the first recorded event.
    logs = list((root / "logs").glob("client.jsonl*"))
    if visited:
        assert logs
    assert all(token not in path.read_text(encoding="utf-8") for path in logs)


def test_failed_server_never_opens_a_window(monkeypatch):
    server = Mock(started=False, should_exit=False)
    work = server.config.app.state.workbench
    work.closing.is_set.return_value = False
    monkeypatch.setattr(launcher, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setitem(sys.modules, "webview", SimpleNamespace(settings={}))
    with pytest.raises(RuntimeError, match="did not start"):
        launcher._serve_desktop(lambda ready: server, object(), "http://127.0.0.1/")
    assert server.should_exit
    work.close.assert_called_once()


@pytest.mark.parametrize("mode", ["error", "timeout"])
def test_api_failure_vetoes_windows_navigation(monkeypatch, mode):
    """pywebview requires an explicit False, even when backend startup raises."""
    window = SimpleNamespace(events=SimpleNamespace(initialized=_Initialization()))
    view = SimpleNamespace(settings={}, renderer="edgechromium", create_window=lambda *a, **k: window)
    waiting = threading.Event()
    server = Mock(started=False, should_exit=False)
    work = server.config.app.state.workbench
    work.closing.is_set.return_value = False

    def make_server(ready):
        if mode == "error":
            raise OSError("Cannot create the cache")
        return server

    def run(sockets):
        waiting.set()
        while not server.should_exit:
            threading.Event().wait(0.005)

    def start(**options):
        if mode == "timeout":
            assert waiting.wait(5)
        assert window.events.initialized.check("edgechromium") is False

    server.run = run
    view.start = start
    monkeypatch.setattr(launcher, "_STARTUP_TIMEOUT", 0.05 if mode == "timeout" else 5)
    monkeypatch.setattr(launcher, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setitem(sys.modules, "webview", view)
    with pytest.raises(TimeoutError if mode == "timeout" else RuntimeError, match="did not start") as info:
        launcher._serve_desktop(make_server, object(), "http://127.0.0.1/")
    if mode == "error":
        assert isinstance(info.value.__cause__, OSError)
    else:
        assert server.should_exit
        work.close.assert_called_once()
    assert not any(thread.name == "cryox-api" for thread in threading.enumerate())
