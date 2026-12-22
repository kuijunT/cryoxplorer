"""Windows desktop SSH process options and bounded, non-sensitive failure reporting."""

import ctypes
import os
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

_ERRORS = {
    "authentication": "Sign in to this SSH host again.",
    "host_changed": "SSH host identity changed. Contact the server administrator.",
    "host_unknown": "Verify the host fingerprint in SSH setup.",
    "cancelled": "SSH sign-in cancelled.",
    "network": "SSH connection interrupted.",
    "agent": "Check the SSH client and the selected remote agent.",
    "helper": "Check the desktop installation or use CryoXplorer-SSH.cmd.",
}


class SshError(ConnectionError):
    """Expose only a fixed reason to the local API, never the SSH transcript."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(_ERRORS[reason])


@dataclass(frozen=True)
class Login:
    """Local-only controls for a single connection request."""

    attempt: str
    silent: bool
    language: str
    theme: str


class CancelEvent:
    """Share only a cancellation bit between the client and its windowed helpers."""

    def __init__(self, name: str = ""):
        self.name = name or "Local\\CryoXplorer-" + uuid4().hex
        kernel = getattr(ctypes, "WinDLL")("kernel32", use_last_error=True)
        self.kernel = kernel
        kernel.OpenEventW.restype = kernel.CreateEventW.restype = ctypes.c_void_p
        # SYNCHRONIZE | EVENT_MODIFY_STATE. Helpers must never create a missing event.
        value = kernel.OpenEventW(0x100002, False, name) if name else kernel.CreateEventW(None, True, False, self.name)
        if not value:
            raise OSError("SSH cancellation event unavailable")
        self.handle = ctypes.c_void_p(value)

    def cancelled(self):
        """Treat a failed wait as cancellation too."""
        return self.kernel.WaitForSingleObject(self.handle, 0) != 258  # WAIT_TIMEOUT

    def cancel(self):
        self.kernel.SetEvent(self.handle)

    def close(self):
        self.kernel.CloseHandle(self.handle)


def _reason(line: bytes) -> str:
    """Map OpenSSH diagnostics to fixed codes. No raw text leaves this function."""
    line = line.lower()
    if any(
        part in line
        for part in (
            b"host identification has changed",
            b"host key has changed",
            b"spoofing detected",
            b"revoked host key",
        )
    ):
        return "host_changed"
    if b"host key verification failed" in line or b"host key is known for" in line:
        return "host_unknown"
    if b"askpass" in line or b"read_passphrase" in line:
        return "helper"
    if any(
        part in line
        for part in (
            b"permission denied",
            b"authentication failed",
            b"authentication failures",
            b"sign_and_send_pubkey",
        )
    ):
        return "authentication"
    if any(
        part in line
        for part in (
            b"connection reset",
            b"connection refused",
            b"timed out",
            b"timeout",
            b"connection closed",
            b"broken pipe",
            b"resolve hostname",
            b"unreachable",
            b"no route to host",
            b"not responding",
        )
    ):
        return "network"
    return ""


class DesktopSsh:
    """Own exactly one SSH process's cancellation event and diagnostics reader."""

    def __init__(self, env: dict, host: str, login: Login):
        self.reason = ""
        self.reader = None
        self.event = None
        env.pop("SSH_ASKPASS", None)
        env.pop("SSH_ASKPASS_PROMPT", None)
        if login.silent:
            return
        helper = Path(sys.executable).with_name("CryoXplorer-Askpass.exe")
        if not helper.is_file():
            raise SshError("helper")
        self.event = CancelEvent()
        env.update(
            SSH_ASKPASS=str(helper),
            SSH_ASKPASS_REQUIRE="force",
            CRYOX_SSH_HOST=host,
            CRYOX_SSH_OWNER=str(os.getpid()),
            CRYOX_SSH_CANCEL=self.event.name,
            CRYOX_SSH_LANGUAGE=login.language,
            CRYOX_SSH_THEME=login.theme,
        )

    def drain(self, pipe):
        """Continuously drain stderr so banners cannot stall the JSON channel."""

        def read():
            with pipe:
                while line := pipe.readline(4096):
                    reason = _reason(line)
                    if reason and (self.reason in {"", "network"} or reason == "host_changed"):
                        self.reason = reason

        self.reader = threading.Thread(target=read, name="ssh-diagnostics", daemon=True)
        self.reader.start()

    def close(self, fallback: str) -> str:
        """Dismiss any remaining prompt, even when SSH exited during authentication."""
        if self.event:
            if self.event.cancelled():
                self.reason = "cancelled"
            self.event.cancel()
            self.event.close()
        if self.reader:
            self.reader.join(timeout=1)
        return self.reason or fallback
