"""Exercise the real loopback app and the desktop lifecycle without a platform GUI."""

import json
import socket
import sys
from http.client import HTTPConnection
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from cryox_client import launcher


class _Initialization:
    """Emulate pywebview's renderer veto before navigating to the private URL."""

    def __iadd__(self, handler):
        self.check = handler
        return self


@pytest.mark.parametrize("renderer", ["edgechromium", "mshtml", "startup-error"])
def test_native_window_api_and_shutdown(monkeypatch, tmp_path, renderer):
    static = tmp_path / "assets"
    static.mkdir()
    (static / "index.html").write_text("<title>CryoXplorer</title>")
    root = tmp_path / "用户 data"
    view = SimpleNamespace(settings={}, renderer=renderer)
    window = SimpleNamespace(events=SimpleNamespace(initialized=_Initialization()))
    visited = []

    def create_window(title, url, **options):
        assert title == "CryoXplorer" and options["maximized"]
        window.url = urlsplit(url)
        return window

    def start(**options):
        assert options["private_mode"] and options["gui"] == "edgechromium"
        if renderer == "startup-error":
            raise OSError("Renderer failed")
        if window.events.initialized.check(renderer):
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
    monkeypatch.setitem(sys.modules, "webview", view)
    monkeypatch.setattr(launcher, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: pytest.fail("Opened a browser"))
    args = ["--desktop", "--data-dir", str(root), "--static", str(static)]
    if renderer == "edgechromium":
        launcher.main(args, desktop_ready=check_api)
        assert visited == [True]
    else:
        with pytest.raises(OSError if renderer == "startup-error" else RuntimeError):
            launcher.main(args, desktop_ready=check_api)
        assert not visited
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
    server = SimpleNamespace(started=False, should_exit=False, run=lambda **kwargs: None)
    monkeypatch.setitem(sys.modules, "webview", SimpleNamespace(settings={}))
    with pytest.raises(RuntimeError, match="did not start"):
        launcher._serve_desktop(server, object(), "http://127.0.0.1/")
    assert server.should_exit
