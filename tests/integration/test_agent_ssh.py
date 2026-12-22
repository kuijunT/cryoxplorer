"""Private, opt-in OpenSSH transport test. No TCP listener, external hosts or user key files."""

import base64
import json
import os
import pty
import pwd
import select
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

import pytest


def _verify_first_contact(connections, config, root, keygen):
    """Confirm only this fixture's freshly generated host key in a private terminal."""
    key = subprocess.check_output([keygen, "-lf", str(root / "host.pub")]).split()[1]
    command = connections.command(dict(config, first_contact=True, probe=True))
    # Attach the terminal in an isolated interpreter. The test runner itself
    # can have other threads, making forkpty or a preexec_fn unsafe here.
    attach = "import fcntl,os,sys,termios;fcntl.ioctl(2,termios.TIOCSCTTY,0);os.execv(sys.argv[1],sys.argv[1:])"
    terminal, slave = pty.openpty()
    try:
        child = subprocess.Popen(
            [sys.executable, "-I", "-S", "-c", attach, *command],
            env=dict(os.environ, LC_ALL="C", SSH_ASKPASS_REQUIRE="never"),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=slave,
            start_new_session=True,
        )
    except OSError:
        os.close(terminal)
        raise
    finally:
        os.close(slave)
    prompted = False
    transcript = b""
    end = time.monotonic() + 15
    try:
        while time.monotonic() < end:
            if not select.select([terminal], [], [], 0.25)[0]:
                continue
            try:
                data = os.read(terminal, 4096)
            except OSError:
                break
            if not data:
                break
            transcript += data
            if not prompted and b"yes/no" in transcript:
                assert key in transcript
                os.write(terminal, b"yes\n")
                prompted = True
    finally:
        os.close(terminal)
        try:
            child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
            raise
    assert prompted and child.returncode == 0
    assert (root / "host.pub").read_text().split()[1] in (root / "known_hosts").read_text()


def _verify_askpass(connections, config, root, keygen):
    """Route real OpenSSH questions to the desktop parser with a disposable, encrypted test key."""
    # Use a separate host file. The only permitted host response is for this test's generated key.
    fingerprint = subprocess.check_output([keygen, "-lf", str(root / "host.pub")]).decode().split()[1]
    answers = root / "questions"
    helper = root / "prompt"
    helper.write_text(
        f"#!{sys.executable}\n"
        "import sys\n"
        f"sys.path.insert(0, {str(Path(connections.__file__).resolve().parents[2])!r})\n"
        "from matcsg_client.connections.askpass import challenge\n"
        "kind, text = challenge(sys.argv[1])\n"
        f"with open({str(answers)!r}, 'a') as output: print(kind, file=output)\n"
        f"if kind == 'host' and text.endswith({fingerprint!r}): print('yes')\n"
        f"elif kind == 'key' and {str(root / 'user')!r} in text: print('fixture-only')\n"
        "else: sys.exit(1)\n"
    )
    helper.chmod(0o700)
    subprocess.run(
        [keygen, "-q", "-p", "-P", "", "-f", str(root / "user")],
        input=b"fixture-only\nfixture-only\n",
        env=dict(os.environ, SSH_ASKPASS_REQUIRE="never"),
        start_new_session=True,
        capture_output=True,
        check=True,
        timeout=10,
    )
    command = connections.command(dict(config, first_contact=True, probe=True, desktop_ssh=True))
    command[1:1] = ["-o", f"UserKnownHostsFile={root}/askpass_hosts"]
    result = subprocess.run(
        command,
        input=b"",
        capture_output=True,
        start_new_session=True,
        timeout=15,
        env=dict(connections._child_env(), SSH_ASKPASS_REQUIRE="force", SSH_ASKPASS=str(helper), LC_ALL="C"),
    )
    assert result.returncode == 0 and b"fixture-only" not in result.stdout + result.stderr
    assert answers.read_text().splitlines() == ["host", "key"]


def _trial_after_disconnect(session, settings, experiment_id):
    """Recover one bounded trial after the original SSH process exits."""
    uid = uuid4().hex
    request = {
        "id": uid,
        "settings": {
            **settings,
            "optimization": {"cpu_budget": 1},
            "relaxation": {"backend": "symmetrix", "model": "test"},
        },
        # The fixture's three-second generation cannot finish in this budget.
        "seconds": 2,
        "reuse": False,
    }
    started = session.call("calibration_start", request)
    connection = session.child
    session.call("check", {"restart": True})
    assert connection.poll() is not None and session.child is not connection
    retried = session.call("calibration_start", request)
    assert retried["id"] == uid and retried["created"] == started["created"]
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        state = session.call("calibration_status", {"id": uid})
        if state["status"] not in {"RUNNING", "PENDING"}:
            break
        time.sleep(0.2)
    result = session.call("calibration_results", {"id": uid})
    assert result["status"] == "BUDGET" and result["completed"] == 0
    assert result["elapsed"] <= request["seconds"]
    assert [row["id"] for row in session.call("list", {})] == [experiment_id]


@pytest.mark.skipif(os.getenv("MATCSG_PRIVATE_SSH") != "1", reason="Requires local OpenSSH sshd -i and the client")
@pytest.mark.parametrize("discover", [False, True])
def test_key_authentication_and_detached_recovery(monkeypatch, discover):
    connections = pytest.importorskip("matcsg_client.connections")
    sshd = shutil.which("sshd") or "/usr/sbin/sshd"
    ssh = shutil.which("ssh")
    keygen = shutil.which("ssh-keygen")
    if not (Path(sshd).is_file() and ssh and keygen):
        pytest.skip("OpenSSH tools unavailable")
    # sshd StrictModes validates the user home and its descendants.
    with tempfile.TemporaryDirectory(dir=Path.home(), prefix="matcsg-transport-") as temp:
        root = Path(temp)
        for name in ("host", "user"):
            subprocess.run([keygen, "-q", "-t", "ed25519", "-N", "", "-f", str(root / name)], check=True)
        address = "[matcsg-loopback]:2222" if discover else "matcsg-loopback"
        if not discover:
            (root / "known_hosts").write_text(address + " " + (root / "host.pub").read_text())
        (root / "weights").write_bytes(b"test checkpoint")
        site = {
            "workspace": str(root / "workspace"),
            "supervisor": "session",
            "models": {"test": str(root / "weights")},
        }
        (root / "resources.json").write_text(json.dumps(site))
        (root / "resources.json").chmod(0o600)
        (root / "buildcell").write_text("#!/bin/sh\nexit 1\n")
        (root / "buildcell").chmod(0o700)
        for name, response in {
            "sinfo": "echo 'compute*|up|3|gpu:device:2'",
            "scontrol": "echo 'PartitionName=compute Default=YES State=UP TotalNodes=3'",
            "sacctmgr": 'if [ "$3" = user ]; then echo "$4|lab"; else echo "private|lab|"; fi',
        }.items():
            (root / name).write_text(f"#!/bin/sh\n{response}\n")
            (root / name).chmod(0o700)
        (root / "ap").write_text(
            f"#!{sys.executable}\n"
            "import time\nfrom pathlib import Path\ntime.sleep(3)\n"
            "Path('sample.cell').write_text('%BLOCK LATTICE_CART\\n4 0 0\\n0 4 0\\n0 0 4\\n%ENDBLOCK LATTICE_CART\\n'"
            "+'%BLOCK POSITIONS_FRAC\\nSi 0 0 0\\n%ENDBLOCK POSITIONS_FRAC\\n')\n"
        )
        (root / "ap").chmod(0o700)
        launch = shlex.join(
            [
                "env",
                f"MATCSG_AGENT_CONFIG={root}/resources.json",
                f"PATH={root}:/usr/bin:/bin",
                f"PYTHONPATH={Path(__file__).resolve().parents[2] / 'src'}",
                sys.executable,
                "-m",
                "matcsg.cli",
                "agent",
            ]
        )
        if discover:
            # Validate the complete SSH command before allowing this one fixed probe.
            (root / "bin").mkdir()
            executable = root / "bin/matcsg"
            executable.write_text(f"#!/bin/sh\nexec {launch}\n")
            executable.chmod(0o700)
            probe = root / "probe.py"
            probe.write_text(
                "import os,sys\n"
                f"expected = {connections._probe_command()!r}\n"
                "if os.environ['SSH_ORIGINAL_COMMAND'] != expected: sys.exit(1)\n"
                f"os.environ['PATH'] = {str(root / 'bin')!r} + ':/usr/bin:/bin'\n"
                f"os.execv(sys.executable, [sys.executable, *{shlex.split(connections._probe_command())[1:]!r}])\n"
            )
            launch = shlex.join([sys.executable, "-I", "-S", str(probe)])
        (root / "server.conf").write_text(
            f"HostKey {root}/host\nAuthorizedKeysFile {root}/user.pub\n"
            f"AllowUsers {pwd.getpwuid(os.getuid()).pw_name}\n"
            # Keep the test shell independent of the account’s startup scripts and computing environment.
            f"SetEnv HOME={root}\n"
            "PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitTTY no\n"
            f"DisableForwarding yes\nForceCommand {launch}\n"
        )
        (root / "client.conf").write_text(
            f"Host matcsg-loopback\n  HostName matcsg-loopback\n  IdentityFile {root}/user\n"
            f"  IdentitiesOnly yes\n  UserKnownHostsFile {root}/known_hosts\n"
            f"  ProxyCommand {sshd} -i -e -f {root}/server.conf\n"
        )
        launcher = root / "ssh"
        launcher.write_text(f'#!/bin/sh\nexec {shlex.quote(ssh)} -F {shlex.quote(str(root / "client.conf"))} "$@"\n')
        launcher.chmod(0o700)
        monkeypatch.setenv("PATH", str(root) + ":" + os.environ["PATH"])
        config: dict[str, str | int] = {"kind": "ssh", "host": "matcsg-loopback"}
        if discover:
            config["port"] = 2222
            _verify_first_contact(connections, config, root, keygen)
        login = connections.Login(uuid4().hex, True, "zh", "light")
        desktop = connections.Session(config, desktop_ssh=True)
        try:
            if discover:
                desktop.environment["directory"] = str(root)
            assert desktop.call("check", {}, login=login)["tools"]["ap"]
            assert desktop.status() == {"connected": True}
            assert desktop.call("list", {}) == []
        finally:
            desktop.close()
        assert desktop.status()["connected"] is False
        uid = uuid4().hex
        request = {
            "id": uid,
            "settings": {
                "name": "reconnect",
                "formulas": ["Si"],
                "seed": "#NFORM=1\n",
                "options": {"num_structures": 1},
                "relaxation": {},
            },
        }
        session = connections.Session(config)
        try:
            if discover:
                found = session.call("discover", {})
                assert found["node"]["cores"] and "" in found["environments"]
                connection = session.child
                assert session.call("node", {})["host"] == found["node"]["host"]
                session.environment["directory"] = str(root)
                with pytest.raises(ValueError, match="Select"):
                    session.call("check", {})
                with pytest.raises(ValueError):
                    session.call("check", {"directory": "~/../unsafe"})
                config["directory"] = str(root)
                checked = session.call("check", {"directory": str(root)})
                assert connection is session.child
                assert session.call("node", {})["disk_free"] > 0
            else:
                checked = session.call("check", {})
            assert checked["tools"]["ap"] and "usage" in checked["features"]
            assert "slurm_resources" in checked["features"]
            inventory = session.call("slurm_resources", {})
            assert not inventory["warnings"] and inventory["accounts"] == ["lab"]
            assert inventory["partitions"][0]["gpus"] == {"device": 2}
            assert "diagnostics" in checked["features"]
            rows = session.call("diagnostics", {"target": {"generator": "pyxtal"}})["checks"]
            assert any(row["key"] == "pyxtal" and row["required"] for row in rows)
            assert not any(row["key"] == "ap" and row["required"] for row in rows)
            if discover:
                drive = root / "storage"
                drive.mkdir(mode=0o700)
                session.call("storage_authorize", {"path": str(drive), "confirmed": True})
                project = session.call("storage_mkdir", {"path": str(drive), "name": "项目 A"})
                request["storage"] = project["path"]
            request["cpu_budget"] = 1
            preview = session.call("validate", request)
            assert preview["resources"]["concurrent"] == preview["resources"]["cpu_limit"] == 1
            request["preview"] = preview["preview"]
            first = session.call("create", request)
            if discover:
                assert Path(first["experiment_dir"]).parent == root / "storage/项目 A"
            assert session.call("status", {"id": uid})["status"] == "RUNNING"
        finally:
            session.close()
        if discover:
            # No SSH session exists while the independent worker finishes.
            time.sleep(5)
        session = connections.Session(config)
        try:
            session.call("check", {})
            assert session.call("create", request) == first
            assert first["resources"]["cpu_budget"] == 1
            assert len(session.call("list", {})) == 1
            for _ in range(100):
                status = session.call("status", {"id": uid})
                if status["status"] != "RUNNING":
                    break
                time.sleep(0.2)
            else:
                pytest.fail("Detached experiment still running after 20 seconds")
            assert status["status"] == "DONE"
            page = session.call("records", {"id": uid})
            assert [row["status"] for row in page["rows"]] == ["GENERATED"]
            files = {"id": uid, "section": "outputs", "path": "Si/generation"}
            item = session.call("files", files)["items"][0]
            files["path"] += "/" + item["name"]
            data = session.call("file_read", files)
            assert base64.b64decode(data["data"]) == (Path(first["output_dir"]) / files["path"]).read_bytes()
            assert session.call("file_structure", files)["elements"] == ["Si"]
            events = session.call("logs", {"id": uid, "task": "Si", "kind": "events"})["text"]
            assert events.count('"action":"create"') == 1
            usage = session.call("usage", {"id": uid})
            assert len(usage["items"]) == 1
            summary = usage["items"][0]["summary"]
            assert summary["status"] == "DONE" and summary["peak_rss"] > 0
            assert summary["through"] - summary["start"] >= 3
            if not discover:
                _trial_after_disconnect(session, request["settings"], uid)
            else:
                # Only this disposable, private registration is eligible. Reconnect
                # with no token and recover the durable acknowledgement by request ID.
                assert {"purge_experiment", "composition_layout"} <= set(checked["features"])
                folder = Path(first["experiment_dir"])
                assert folder == root / "storage/项目 A" / f"reconnect-{uid[:8]}"
                subject = {"id": uid, "config_hash": first["config_hash"]}
                ticket = session.call("purge_preview", subject)
                receipt = {**subject, "request_id": ticket["request_id"]}
                result = session.call("purge", {**receipt, "name": "reconnect", "token": ticket["token"]})
                assert result["state"] == "deleted" and not folder.exists()
                session.close()
                session = connections.Session(config)
                session.call("check", {})
                assert session.call("purge_status", receipt) == result
                assert session.call("list", {}) == [] and (root / "weights").read_bytes() == b"test checkpoint"
        finally:
            session.close()
        if discover:
            _verify_askpass(connections, config, root, keygen)
            (root / "known_hosts").write_text(address + " " + (root / "user.pub").read_text())
            session = connections.Session(config, desktop_ssh=True)
            try:
                with pytest.raises(connections.SshError) as failure:
                    session.call("check", {}, login=login)
                assert failure.value.reason == "host_changed"
            finally:
                session.close()
