"""Persistent protocol sessions over local pipes or the operating system's SSH client."""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from cryox_client import PROTOCOL

MAX_REPLY = 32 * 1024 * 1024
HOST = re.compile(r"(?:[A-Za-z0-9_][\w.-]{0,63}@)?[A-Za-z0-9_][\w.-]{0,252}", re.ASCII)
ALIAS = re.compile(r"[A-Za-z0-9_][\w.-]{0,252}", re.ASCII)


def aliases() -> list[str]:
    """List literal Host names. Never evaluate Include, Match, or shell directives."""
    path = Path.home() / ".ssh" / "config"
    try:
        if not path.is_file() or path.stat().st_size > 1024 * 1024:
            return []
        lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return []
    names = set()
    for line in lines:
        match = re.match(r"^\s*host(?:\s*=\s*|\s+)(.*)", line, re.IGNORECASE)
        if match:
            for field in match[1].partition("#")[0].split():
                name = field.removeprefix('"').removesuffix('"')
                if ALIAS.fullmatch(name):
                    names.add(name)
    return sorted(names, key=str.casefold)[:512]


def _probe_source():
    """Build one fixed SSH command. All choices go over the JSON channel."""
    package = Path(__file__).resolve().parents[1]
    probe = package / "remote_node.txt"
    if package.parent.name == "src" and package.parent.parent.name == "client":
        source = package.parents[2] / "src/cryoxplorer/agent/node.py"
        if source.is_file():
            probe = source
    return probe.read_text(encoding="utf-8")


def _probe_command():
    return "python3 -I -S -B -u -c " + shlex.quote(_probe_source())


def command(environment: dict) -> list[str]:
    """Only a validated destination and optional numeric port can come from the UI."""
    if environment["kind"] == "local":
        if sys.platform != "linux":
            raise ValueError("Direct computation requires Linux. Select an SSH host.")
        if environment.get("probe"):
            executable = shutil.which("python3") if getattr(sys, "frozen", False) else sys.executable
            if not executable or not os.path.isabs(executable):
                raise FileNotFoundError("Install Python 3.8+ for environment discovery")
            return [executable, "-I", "-S", "-B", "-u", "-c", _probe_source()]
        executable = os.environ.get("CRYOX_PROGRAM") or shutil.which("cryox")
        if not executable or not os.path.isabs(executable):
            raise FileNotFoundError("Install the Linux core and expose cryox in PATH or set CRYOX_PROGRAM")
        return [executable, "agent"]
    if environment["kind"] != "ssh" or not HOST.fullmatch(environment["host"]):
        raise ValueError("Use an SSH alias or user@hostname")
    port = environment.get("port")
    if port is not None and (type(port) is not int or not 1 <= port <= 65535):
        raise ValueError("Invalid SSH port")
    executable = shutil.which("ssh")
    if not executable:
        raise FileNotFoundError("Install the system OpenSSH client")
    return [
        executable,
        "-T",
        "-a",
        "-x",
        "-o",
        "StrictHostKeyChecking=ask" if environment.get("first_contact") else "StrictHostKeyChecking=yes",
        "-o",
        "UpdateHostKeys=no",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        "PermitLocalCommand=no",
        "-o",
        "ConnectTimeout=15",
        "-o",
        "ServerAliveInterval=20",
        "-o",
        "ServerAliveCountMax=3",
        *(["-p", str(port)] if port else []),
        "--",
        environment["host"],
        _probe_command() if environment.get("probe") else "cryox agent",
    ]


def _child_env():
    env = os.environ.copy()
    # A frozen client must not inject its libraries into the scientific interpreter or OpenSSH.
    if getattr(sys, "frozen", False):
        if "LD_LIBRARY_PATH_ORIG" in env:
            env["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH_ORIG"]
        else:
            env.pop("LD_LIBRARY_PATH", None)
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    env["SSH_ASKPASS_REQUIRE"] = "never"
    return env


def _console_flags(kind: str) -> int:
    """Give Windows OpenSSH its own terminal when started by a window-only client."""
    if sys.platform == "win32" and kind == "ssh" and sys.stdin is None:
        return subprocess.CREATE_NEW_CONSOLE
    return 0


class Session:
    """Serialize a single host's request/reply pairs. Never retry mutations implicitly."""

    def __init__(self, environment: dict):
        self.environment = environment.copy()
        self.probing = False
        self.lock = threading.Lock()
        self.child = None
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="agent-io")

    def _exchange(self, child, message):
        child.stdin.write(message)
        child.stdin.flush()
        return child.stdout.readline(MAX_REPLY + 1)

    def _disconnect(self):
        self.probing = False
        child, self.child = self.child, None
        if child is None:
            return
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        for pipe in (child.stdin, child.stdout):
            if pipe is not None:
                pipe.close()

    def close(self):
        """Close the transport, never the scientific job."""
        with self.lock:
            self._disconnect()
            self.executor.shutdown(wait=False, cancel_futures=True)

    def call(self, op: str, data: dict):
        """Keep discovery, explicit selection and subsequent work on the same SSH channel."""
        ssh = self.environment["kind"] == "ssh"
        select = op == "check" and "directory" in data
        discovery = op == "discover"
        if (select or discovery) and self.environment["kind"] not in {"local", "ssh"}:
            raise ValueError("Environment discovery requires an SSH connection")
        with self.lock:
            if (op == "check" and data.get("restart")) or ((discovery or select and not ssh) and not self.probing):
                self._disconnect()
            opening = self.child is None or self.child.poll() is not None
            if opening:
                self._disconnect()
                if ssh and op not in {"check", "discover"}:
                    raise ConnectionError("Reconnect in Environments. Use the local terminal for SSH authentication.")
                self.probing = not data.get("direct_agent") and (
                    discovery or select or bool(self.environment.get("directory"))
                )
                self.child = subprocess.Popen(
                    command(
                        dict(self.environment, probe=self.probing, first_contact=discovery or data.get("direct_agent"))
                    ),
                    env=_child_env(),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    creationflags=_console_flags(self.environment["kind"]),
                    stderr=None,
                )
            if self.probing and op == "check" and not select and not opening:
                raise ValueError("Select a computational environment first")
            if self.probing and op == "check":
                directory = data.get("directory", self.environment.get("directory", ""))
                self._send("activate", {"directory": directory})
                self.probing = False
            elif select:
                raise ValueError("Start discovery before selecting an environment")
            elif self.probing and op not in {"discover", "node"}:
                raise ValueError("Select a computational environment first")
            result = self._send(op, {} if select else data)
            if select:
                self.environment["directory"] = data["directory"]
            elif op == "check" and data.get("direct_agent"):
                self.environment["directory"] = ""
            return result

    def _send(self, op, data):
        request_id = uuid4().hex
        message = (
            json.dumps(
                {"version": PROTOCOL, "request_id": request_id, "op": op, "data": data},
                ensure_ascii=False,
                allow_nan=False,
            ).encode()
            + b"\n"
        )
        if len(message) > 4 * 1024 * 1024:
            raise ValueError("Request exceeds 4 MiB")
        try:
            raw = self.executor.submit(self._exchange, self.child, message).result(timeout=180)
            if not raw or len(raw) > MAX_REPLY:
                raise ConnectionError("Agent unavailable or response too large. Check the terminal and reconnect.")
            reply = json.loads(raw)
            if reply.get("version") != PROTOCOL or reply.get("request_id") != request_id:
                raise ConnectionError("Incompatible agent protocol. Check client and core versions.")
        except (OSError, ValueError, AttributeError) as error:
            self._disconnect()
            raise ConnectionError(str(error) or "Agent timed out. Reconnect before retrying.") from error
        if "error" in reply:
            raise ValueError(f"{reply.get('kind', 'Agent')}: {reply['error']}")
        return reply["result"]
