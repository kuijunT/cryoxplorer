"""Transport, diagnostic retention, dry startup and storage failure tests."""

import json
import os
import sys
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import uvicorn
from cryox_client import PROTOCOL, connections, launcher, settings
from cryox_client.connections import Session, command
from cryox_client.settings import Diagnostics, Preferences


@pytest.mark.parametrize("host", ["--bad", " ;id", "remote\n", "x -p 2", "", "bad/user", "user@host:22", "a@@b"])
def test_host_is_one_fixed_ssh_argument(host):
    with pytest.raises(ValueError):
        command({"kind": "ssh", "host": host})


def test_host_key_verification_and_child_environment(monkeypatch):
    monkeypatch.setattr(connections.shutil, "which", lambda program: "/trusted/" + program)
    argv = command({"kind": "ssh", "host": "user@server"})
    assert argv[-3:] == ["--", "user@server", "cryox agent"]
    assert "StrictHostKeyChecking=yes" in argv and "ClearAllForwardings=yes" in argv
    monkeypatch.setenv("PYTHONPATH", "secret")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "original")
    monkeypatch.setenv("LD_LIBRARY_PATH", "frozen")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    env = connections._child_env()
    assert "PYTHONPATH" not in env and env["LD_LIBRARY_PATH"] == "original"
    assert env["SSH_ASKPASS_REQUIRE"] == "never"
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(ValueError):
        command({"kind": "local"})


def test_windows_ssh_hides_console_only_for_windowed_connections(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(connections, "sys", SimpleNamespace(platform="win32", stdin=None))
    monkeypatch.setattr(connections.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    assert connections._console_flags("ssh") == 0x08000000
    assert connections._console_flags("local") == 0
    monkeypatch.setattr(connections.sys, "stdin", object())
    assert connections._console_flags("ssh") == 0


@pytest.mark.parametrize("problem", ["old", "invalid", "truncated", "error"])
def test_bounded_stdio_protocol_disconnect_never_retries_mutations(tmp_path, monkeypatch, problem):
    script = tmp_path / "agent.py"
    script.write_text(
        "import json,sys\n"
        "for line in sys.stdin:\n"
        "    request=json.loads(line)\n"
        "    reply={'version':1,'request_id':request['request_id'],'result':request['op']}\n"
        "    mode=request['data'].get('mode')\n"
        "    if mode=='old': reply['version']=0\n"
        "    if mode=='error': reply['error']='bad inputs'\n"
        "    if mode=='truncated': break\n"
        "    print('malformed' if mode=='invalid' else json.dumps(reply),flush=True)\n"
    )
    monkeypatch.setattr(connections, "command", lambda _: [sys.executable, str(script)])
    session = Session({"kind": "ssh", "host": "test"})
    try:
        with pytest.raises(ConnectionError):
            session.call("create", {})
        assert session.call("check", {}) == "check"
        original = session.child
        assert session.call("check", {"restart": True}) == "check"
        assert original.poll() is not None and session.child is not original
        assert session.call("list", {}) == "list"
        with pytest.raises(ValueError if problem == "error" else ConnectionError):
            session.call("create", {"mode": problem})
        if problem != "error":
            assert session.child is None
            with pytest.raises(ConnectionError):
                session.call("create", {})
        assert session.call("check", {}) == "check"
        with pytest.raises(ValueError, match="4 MiB"):
            session.call("validate", {"seed": "x" * 4_200_000})
    finally:
        session.close()


def test_disk_full_does_not_publish_preferences(tmp_path, monkeypatch):
    prefs = Preferences(tmp_path)
    prefs.template("Si", {"seed": "first"})
    old = (tmp_path / "templates.json").read_bytes()

    def fail(_):
        raise OSError("device full")

    monkeypatch.setattr(os, "fsync", fail)
    with pytest.raises(OSError, match="full"):
        prefs.template("Si", {"seed": "second"})
    assert prefs.templates["Si"]["seed"] == "first"
    assert (tmp_path / "templates.json").read_bytes() == old
    assert {file.name for file in tmp_path.iterdir()} == {"templates.json"}


def test_diagnostic_expiry_mixed_files_and_redaction(tmp_path):
    folder = tmp_path / "logs"
    folder.mkdir()
    uid = uuid4().hex
    expired = {"time": (datetime.now(UTC) - timedelta(days=35)).isoformat(), "operation": "expired"}
    keep = {"time": settings.utc(), "operation": "check", "level": "INFO", "experiment": uid}
    file = folder / "client.jsonl"
    file.write_text(json.dumps(expired) + "\n" + json.dumps(keep) + "\nmalformed\n")
    diag = Diagnostics(tmp_path)
    try:
        diag.log("status", "local", uid, RuntimeError("password=private"))
        result = diag.preview(level="ERROR", experiment=uid)
        assert result["protocol"] == PROTOCOL and len(result["events"]) == 1
        assert result["events"][0]["result"] == "RuntimeError"
        assert len(diag.preview()["events"]) == 2
        assert not any(value in file.read_text() for value in ("expired", "private", "malformed"))
        diag.handler.maxBytes = 500
        for _ in range(10):
            diag.log("check")
        assert len(list(folder.glob("client.jsonl*"))) == 5
    finally:
        diag.handler.close()


def test_launcher_only_binds_loopback_and_requires_built_assets(tmp_path, monkeypatch):
    args = ["--no-browser", "--data-dir", str(tmp_path / "data"), "--static", str(tmp_path)]
    with pytest.raises(SystemExit):
        launcher.main(args)
    (tmp_path / "index.html").write_text("test")
    ports = []

    def inspect_server(server, sockets):
        address, port = sockets[0].getsockname()
        assert address == "127.0.0.1" and port
        assert not server.config.access_log and not server.config.proxy_headers
        ports.append(port)
        server.config.app.state.workbench.close()

    monkeypatch.setattr(uvicorn.Server, "run", inspect_server)
    launcher.main(args)
    assert len(ports) == 1


def test_desktop_wraps_same_private_session_and_shuts_down(monkeypatch):
    import threading
    from types import SimpleNamespace

    monkeypatch.setattr(launcher, "sys", SimpleNamespace(platform="linux"))
    server = SimpleNamespace(should_exit=False, started=False)
    stopped = threading.Event()
    listener = object()
    calls = []

    def make_server(ready):
        def run(sockets):
            assert sockets == [listener]
            server.started = True
            ready.set()
            while not server.should_exit:
                stopped.wait(0.01)
            stopped.set()

        server.run = run
        return server

    def create_window(title, url, **options):
        assert server.started
        calls.append((title, url, options["width"]))

    def start(private_mode):
        assert private_mode

    module = SimpleNamespace(create_window=create_window, start=start, settings={})
    monkeypatch.setattr(launcher, "importlib", SimpleNamespace(import_module=lambda _: module))
    url = "http://127.0.0.1:1234/#session=test"
    launcher._serve_desktop(make_server, listener, url)
    assert stopped.is_set() and calls == [("CryoXplorer", url, 1440)]
    assert module.settings == {
        "ALLOW_DOWNLOADS": True,
        "ALLOW_FILE_URLS": False,
        "OPEN_EXTERNAL_LINKS_IN_BROWSER": True,
    }
