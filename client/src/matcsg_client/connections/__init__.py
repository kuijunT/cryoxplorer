"""Persistent protocol sessions over local pipes or the operating system's SSH client."""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from uuid import uuid4

from matcsg_client import PROTOCOL
from matcsg_client.connections.desktop import DesktopSsh, Login, SshError

REPLY_TIMEOUT = 180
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
        source = package.parents[2] / "src/matcsg/agent/node.py"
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
        executable = os.environ.get("MATCSG_PROGRAM") or shutil.which("matcsg")
        if not executable or not os.path.isabs(executable):
            raise FileNotFoundError("Install the Linux core and expose matcsg in PATH or set MATCSG_PROGRAM")
        return [executable, "agent"]
    if environment["kind"] != "ssh" or not HOST.fullmatch(environment["host"]):
        raise ValueError("Use an SSH alias or user@hostname")
    port = environment.get("port")
    if port is not None and (type(port) is not int or not 1 <= port <= 65535):
        raise ValueError("Invalid SSH port")
    native = environment.get("desktop_ssh")
    silent = environment.get("silent")
    executable = shutil.which("ssh.exe" if native and sys.platform == "win32" else "ssh")
    if not executable:
        if native:
            raise SshError("agent")
        raise FileNotFoundError("Install the system OpenSSH client")
    return [
        executable,
        "-T",
        "-a",
        "-x",
        "-o",
        "StrictHostKeyChecking=ask" if environment.get("first_contact") and not silent else "StrictHostKeyChecking=yes",
        *(["-o", "BatchMode=yes"] if silent else []),
        *(["-o", "NumberOfPasswordPrompts=1", "-o", "FingerprintHash=sha256"] if native else []),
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
        _probe_command() if environment.get("probe") else "matcsg agent",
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


def windowed() -> bool:
    """Keep terminal launchers interactive even on Windows."""
    return sys.platform == "win32" and (
        sys.stdin is None or Path(getattr(sys, "executable", "")).name.lower() == "pythonw.exe"
    )


def _console_flags(kind: str) -> int:
    """Never allocate a console for SSH launched from the desktop window."""
    if sys.platform == "win32" and kind == "ssh" and windowed():
        return subprocess.CREATE_NO_WINDOW
    return 0


class Session:
    """Serialize a single host's request/reply pairs. Never retry mutations implicitly."""

    def __init__(self, environment: dict, *, desktop_ssh=False):
        self.environment = environment.copy()
        self.probing = False
        self.lock = threading.Lock()
        self.child = None
        self.desktop = desktop_ssh and environment["kind"] == "ssh"
        self.transport = None
        self.reason = "network"
        self.control = threading.Lock()
        self.attempt = ""
        self.cancelled = deque(maxlen=32)
        self.closed = False
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="agent-io")

    def _exchange(self, child, message):
        child.stdin.write(message)
        child.stdin.flush()
        return child.stdout.readline(MAX_REPLY + 1)

    def _disconnect(self, fallback="network"):
        self.probing = False
        with self.control:
            child, self.child = self.child, None
            transport, self.transport = self.transport, None
        if child is not None:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
        if transport:
            self.reason = transport.close(fallback)
        if child is not None:
            for pipe in (child.stdin, child.stdout):
                if pipe is not None:
                    pipe.close()

    def interrupt(self, attempt: str = ""):
        """Interrupt only the requested login, or stop the entire session on shutdown."""
        with self.control:
            if attempt:
                # A cancel may arrive before the request acquires the I/O lock.
                self.cancelled.append(attempt)
                if attempt != self.attempt:
                    return
            else:
                self.closed = True
            if self.transport and self.transport.event:
                self.transport.event.cancel()
            if self.child is not None and self.child.poll() is None:
                self.child.terminate()

    def status(self):
        """Poll only the local process. Never open a channel or send a remote request."""
        with self.control:
            if self.child is not None and self.child.poll() is None:
                return {"connected": True}
            return {"connected": False, "ssh_error": (self.transport and self.transport.reason) or self.reason}

    def close(self):
        """Close the transport, never the scientific job."""
        if self.desktop:
            self.interrupt()
        with self.lock:
            self._disconnect()
            self.executor.shutdown(wait=False, cancel_futures=True)

    def _start(self, first_contact: bool, login: Login | None):
        if self.desktop and login is None:
            raise SshError(self.reason)
        env = _child_env()
        argv = command(
            dict(
                self.environment,
                probe=self.probing,
                first_contact=first_contact,
                desktop_ssh=self.desktop,
                silent=bool(login and login.silent),
            )
        )
        with self.control:
            if self.closed or self.attempt in self.cancelled:
                raise SshError("cancelled")
            if login:
                self.transport = DesktopSsh(env, self.environment["host"], login)
            try:
                self.child = subprocess.Popen(
                    argv,
                    env=env,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    creationflags=_console_flags(self.environment["kind"]) if self.desktop else 0,
                    stderr=subprocess.PIPE if self.transport else None,
                )
            except OSError:
                if self.transport:
                    self.transport.close("agent")
                    self.transport = None
                    raise SshError("agent") from None
                raise
            if self.transport:
                self.reason = "network"
                self.transport.drain(self.child.stderr)

    def call(self, op: str, data: dict, *, login: Login | None = None):
        """Keep discovery, explicit selection and subsequent work on the same SSH channel."""
        with self.lock:
            if not login:
                return self._request(op, data, None)
            with self.control:
                if self.closed or login.attempt in self.cancelled:
                    raise SshError("cancelled")
                self.attempt = login.attempt
            try:
                return self._request(op, data, login)
            finally:
                with self.control:
                    self.attempt = ""
                    cancelled = self.closed or login.attempt in self.cancelled
                if cancelled:
                    self._disconnect()
                    self.reason = "cancelled"
                    raise SshError("cancelled")

    def _request(self, op: str, data: dict, login: Login | None):
        ssh = self.environment["kind"] == "ssh"
        select = op == "check" and "directory" in data
        discovery = op == "discover"
        if (select or discovery) and self.environment["kind"] not in {"local", "ssh"}:
            raise ValueError("Environment discovery requires an SSH connection")
        if (op == "check" and data.get("restart")) or ((discovery or select and not ssh) and not self.probing):
            self._disconnect()
        opening = self.child is None or self.child.poll() is not None
        if opening:
            self._disconnect()
            if ssh and op not in {"check", "discover"}:
                if self.desktop:
                    raise SshError(self.reason)
                raise ConnectionError("Reconnect in Environments. Use the local terminal for SSH authentication.")
            self.probing = not data.get("direct_agent") and (
                discovery or select or bool(self.environment.get("directory"))
            )
            self._start(discovery or bool(data.get("direct_agent")), login)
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
            future = self.executor.submit(self._exchange, self.child, message)
            if self.attempt and self.transport and self.transport.event:
                # A native Cancel must also stop SSH if it tries the next authentication method.
                deadline = time.monotonic() + REPLY_TIMEOUT
                while not future.done() and not self.transport.event.cancelled():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError
                    wait([future], timeout=min(remaining, 0.15))
                if self.transport.event.cancelled():
                    raise SshError("cancelled")
            raw = future.result(timeout=REPLY_TIMEOUT)
            if not raw or len(raw) > MAX_REPLY:
                raise ConnectionError("Agent unavailable or response too large. Check the terminal and reconnect.")
            reply = json.loads(raw)
            if reply.get("version") != PROTOCOL or reply.get("request_id") != request_id:
                raise ConnectionError("Incompatible agent protocol. Check client and core versions.")
        except (OSError, ValueError, AttributeError) as error:
            fallback = "agent" if self.attempt and not isinstance(error, TimeoutError) else "network"
            self._disconnect(fallback)
            if self.desktop:
                raise SshError(self.reason) from None
            raise ConnectionError(str(error) or "Agent timed out. Reconnect before retrying.") from error
        if "error" in reply:
            raise ValueError(f"{reply.get('kind', 'Agent')}: {reply['error']}")
        return reply["result"]
