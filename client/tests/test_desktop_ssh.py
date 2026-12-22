"""Exercise desktop SSH isolation, cancellation and prompt parsing without real credentials."""

import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cryox_client import connections
from cryox_client.connections import Session, desktop
from cryox_client.connections.askpass import challenge
from cryox_client.connections.desktop import DesktopSsh, Login, SshError

HOST = {"kind": "ssh", "host": "lab"}
KEY = "SHA256:" + "a" * 43
PROMPT = (
    "The authenticity of host 'lab (192.0.2.1)' can't be established.\r\n"
    f"ED25519 key fingerprint is {KEY}.\r\nThis key is not known by any other names.\r\n"
    "Are you sure you want to continue connecting (yes/no/[fingerprint])? "
)


def test_host_verification_requires_a_complete_fingerprint_and_explicit_question():
    assert challenge(PROMPT) == ("host", f"lab (192.0.2.1)\nED25519  {KEY}")
    for prompt in (
        PROMPT.replace(KEY, KEY[:-1]),
        PROMPT.replace("ED25519", "WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!\nED25519"),
        PROMPT.split("Are you")[0],
        "Continue (yes/no)?",
        "!!! REVOKED HOST KEY !!!",
        "",
    ):
        with pytest.raises(ValueError):
            challenge(prompt)
    with pytest.raises(ValueError):
        challenge("Allow forwarded key?", "confirm")


@pytest.mark.parametrize(
    "prompt,expected",
    [
        ("Enter passphrase for key 'path':", "key"),
        ("user@server's password:", "password"),
        ("Verification code:", "otp"),
        ("TOTP:", "otp"),
        ("MFA step 2: ", "challenge"),
    ],
)
def test_multi_stage_login(prompt, expected):
    assert challenge(prompt) == (expected, prompt.strip())


def test_interactive_helper_is_child_local_and_silent_login_cannot_prompt(monkeypatch, tmp_path):
    class Event:
        name = "Local\\test"
        done = False

        def cancelled(self):
            return self.done

        def cancel(self):
            self.done = True

        def close(self):
            assert self.done

    monkeypatch.setattr(desktop, "CancelEvent", Event)
    monkeypatch.setattr(desktop, "sys", SimpleNamespace(executable=str(tmp_path / "pythonw.exe")))
    monkeypatch.setenv("SSH_ASKPASS", "external-program")
    monkeypatch.setenv("SSH_ASKPASS_PROMPT", "confirm")
    monkeypatch.setattr(connections.shutil, "which", lambda name: "/trusted/ssh")
    env = connections._child_env()
    login = Login(uuid4().hex, False, "en", "dark")
    with pytest.raises(SshError, match="installation"):
        DesktopSsh(env, "lab", login)
    helper = tmp_path / "CryoXplorer-Askpass.exe"
    helper.touch()
    interactive = DesktopSsh(env, "lab", login)
    assert env["SSH_ASKPASS_REQUIRE"] == "force" and env["SSH_ASKPASS"] == str(helper)
    assert env["CRYOX_SSH_LANGUAGE"] == "en" and env["CRYOX_SSH_THEME"] == "dark"
    assert "SSH_ASKPASS_PROMPT" not in env
    assert os.environ["SSH_ASKPASS"] == "external-program"
    assert "StrictHostKeyChecking=ask" in connections.command(dict(HOST, first_contact=True, desktop_ssh=True))
    interactive.event.cancel()
    assert interactive.close("agent") == "cancelled"
    env = connections._child_env()
    automatic = DesktopSsh(env, "lab", Login(uuid4().hex, True, "zh", "light"))
    assert "SSH_ASKPASS" not in env and env["SSH_ASKPASS_REQUIRE"] == "never"
    assert automatic.event is None
    argv = connections.command(dict(HOST, first_contact=True, desktop_ssh=True, silent=True))
    assert "BatchMode=yes" in argv and "StrictHostKeyChecking=yes" in argv


@pytest.mark.parametrize(
    "message,reason",
    [
        ("user@host: Permission denied (publickey,password).", "authentication"),
        ("WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!\nHost key verification failed.", "host_changed"),
        ("No ED25519 host key is known for lab", "host_unknown"),
        ("Connection timed out", "network"),
        ("exec askpass failed", "helper"),
        ("cryox: command not found", "agent"),
    ],
)
def test_ssh_stderr_is_drained_and_never_returned(monkeypatch, message, reason):
    code = f"import sys;sys.stderr.write('x'*80000+'\\nprivate-marker '+{message!r}+'\\n')"
    monkeypatch.setattr(connections, "command", lambda _: [sys.executable, "-c", code])
    session = Session(HOST, desktop_ssh=True)
    try:
        with pytest.raises(SshError) as exc:
            session.call("check", {}, login=Login(uuid4().hex, True, "en", "dark"))
        assert exc.value.reason == reason
        assert "private-marker" not in str(exc.value)
        assert session.status() == {"connected": False, "ssh_error": reason}
        assert session.child is None
    finally:
        session.close()


@pytest.mark.parametrize("shutdown", [False, True])
def test_interrupt_pending_read_does_not_wait_for_protocol_lock(monkeypatch, shutdown):
    monkeypatch.setattr(connections, "command", lambda _: [sys.executable, "-c", "import time; time.sleep(12)"])
    session = Session(HOST, desktop_ssh=True)
    login = Login(uuid4().hex, True, "zh", "light")
    try:
        with ThreadPoolExecutor() as pool:
            future = pool.submit(session.call, "check", {}, login=login)
            end = time.monotonic() + 3
            while not session.status()["connected"] and time.monotonic() < end:
                time.sleep(0.01)
            child = session.child
            session.interrupt(uuid4().hex)
            assert child.poll() is None
            session.interrupt("" if shutdown else login.attempt)
            with pytest.raises(SshError) as exc:
                future.result(timeout=3)
            assert exc.value.reason == "cancelled"
            assert child.poll() is not None and session.child is None
        with pytest.raises(SshError):
            session.call("check", {}, login=login)
    finally:
        session.close()


def test_desktop_never_reopens_on_read_or_replays_a_mutation(monkeypatch, tmp_path):
    log = tmp_path / "operations"
    script = """import json,sys
for line in sys.stdin:
    row=json.loads(line)
    with open(sys.argv[1],'a') as stream:
        print(row['op'],row['data'],file=stream)
    if row['op']=='create': break
    print(json.dumps(dict(version=1,request_id=row['request_id'],result='ok')),flush=True)
"""
    monkeypatch.setattr(connections, "command", lambda _: [sys.executable, "-c", script, str(log)])
    session = Session(HOST, desktop_ssh=True)
    try:
        with pytest.raises(SshError):
            session.call("check", {})
        for op in ("create", "status"):
            session.call("check", {}, login=Login(uuid4().hex, True, "en", "dark"))
            if op == "create":
                with pytest.raises(SshError):
                    session.call(op, {})
                with pytest.raises(SshError):
                    session.call("status", {})
            else:
                assert session.call(op, {}) == "ok"
        assert log.read_text().splitlines() == ["check {}", "create {}", "check {}", "status {}"]
    finally:
        session.close()


@pytest.mark.parametrize("cancelled", [True, False])
def test_prompt_cancel_or_timeout_closes_interactive_transport(tmp_path, monkeypatch, cancelled):
    class Event:
        name = "Local\\test"
        closed = False
        signalled = False

        def cancelled(self):
            return cancelled or self.signalled

        def cancel(self):
            self.signalled = True

        def close(self):
            self.closed = True

    event = Event()
    (tmp_path / "CryoXplorer-Askpass.exe").touch()
    monkeypatch.setattr(desktop, "CancelEvent", lambda: event)
    monkeypatch.setattr(desktop, "sys", SimpleNamespace(executable=str(tmp_path / "pythonw.exe")))
    monkeypatch.setattr(connections, "command", lambda _: [sys.executable, "-c", "import time; time.sleep(12)"])
    monkeypatch.setattr(connections, "REPLY_TIMEOUT", 0.2)
    session = Session(HOST, desktop_ssh=True)
    try:
        with pytest.raises(SshError) as exc:
            session.call("check", {}, login=Login(uuid4().hex, False, "zh", "light"))
        assert exc.value.reason == ("cancelled" if cancelled else "network")
        assert session.child is None and event.closed and event.signalled
    finally:
        session.close()


@pytest.mark.parametrize(
    "file_type,answer,expected",
    [(3, "口令-fixture", 0), (3, None, 1), (3, "one\ntwo", 1), (1, "not-a-pipe", 1), (3, "x" * 1023, 1)],
)
def test_native_response_requires_inherited_pipe(monkeypatch, capsys, file_type, answer, expected):
    """Exercise the native answer boundary with a fake Win32 pipe, without opening a real dialog."""
    from unittest.mock import Mock

    from cryox_client.connections import askpass

    event = Mock()
    event.cancelled.return_value = False
    kernel = Mock()
    kernel.GetStdHandle.return_value = 37
    kernel.GetFileType.return_value = file_type
    writes = []

    def write(pipe, data, size, written, overlapped):
        assert pipe.value == 37 and len(data) == size and overlapped is None
        writes.append(data)
        written._obj.value = size
        return True

    kernel.WriteFile.side_effect = write
    prompt = Mock(return_value=answer)
    argv = ["CryoXplorer-Askpass.exe", "Enter passphrase for key 'fixture':"]
    monkeypatch.setattr(askpass, "sys", SimpleNamespace(platform="win32", argv=argv))
    monkeypatch.setattr(askpass.ctypes, "WinDLL", lambda _: kernel, raising=False)
    monkeypatch.setattr(askpass, "CancelEvent", lambda name: event)
    monkeypatch.setattr(askpass, "_dialog", prompt)
    monkeypatch.setenv("CRYOX_SSH_CANCEL", "test")
    monkeypatch.delenv("SSH_ASKPASS_PROMPT", raising=False)
    assert askpass.main() == expected
    assert writes == ([answer.encode() + b"\n"] if expected == 0 else [])
    assert capsys.readouterr() == ("", "")
    assert "口令-fixture" not in str(argv) and "口令-fixture" not in os.environ.values()
    if file_type == 3:
        event.close.assert_called_once()
        if answer is None:
            event.cancel.assert_called_once()
    else:
        prompt.assert_not_called()
