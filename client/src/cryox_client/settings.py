"""User-local registrations, preferences and allowlisted diagnostics."""

import json
import logging
import os
import platform
import re
import sys
import tempfile
import threading
from datetime import UTC, datetime, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path
from uuid import uuid4

from cryox_client import PROTOCOL, __version__
from cryox_client.connections import HOST


def data_dir() -> Path:
    """Choose a private user-level data root, independent of the application installation."""
    if os.name == "nt":
        return Path(os.environ["LOCALAPPDATA"]) / "CryoXplorer"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "cryoxplorer"


def utc():
    return datetime.now(UTC).isoformat()


def _read(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _write(path, data):
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as temp:
        staging = Path(temp.name)
        try:
            temp.write(text)
            temp.flush()
            os.fsync(temp.fileno())
        except OSError:
            temp.close()
            staging.unlink(missing_ok=True)
            raise
    try:
        staging.replace(path)
    finally:
        staging.unlink(missing_ok=True)


def _validate_slurm(options: dict) -> None:
    """Validate the scheduler flags before persisting them on the client."""
    for key, value in options.items():
        if key == "cpus_per_task":
            if not 1 <= value <= 65536:
                raise ValueError("Invalid CPU count")
        elif not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_:.,-]{0,127}", value):
            raise ValueError(f"Invalid Slurm {key}")


def _slurm_defaults(defaults: dict) -> dict:
    """Compare legacy shared defaults using the same device split as the resource selector."""
    if "gpu_slurm" in defaults:
        return defaults
    shared = defaults.get("slurm", {})
    gpu = any(flag.partition(":")[0] == "gpu" for flag in shared.get("gres", "").split(","))
    limits = {key: value for key, value in shared.items() if key not in {"partition", "account", "gres"}}
    return {"slurm": limits if gpu else shared, "gpu_slurm": shared if gpu else limits}


class Preferences:
    """Keep connection names and parameter templates out of the rebuildable index."""

    def __init__(self, root: Path):
        if root.is_symlink():
            raise ValueError("Use a private data directory without symbolic links")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name == "posix" and (root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o022):
            raise PermissionError("Use a private user-owned client data directory")
        for name in ("settings.json", "templates.json", "environments.json", "cache.sqlite3", "logs"):
            if (root / name).is_symlink():
                raise ValueError("Client data files cannot be symlinks")
        self.root = root
        self.lock = threading.RLock()
        self.environments: dict[str, dict] = {"demo": {"id": "demo", "kind": "demo", "name": "Demo"}}
        if sys.platform == "linux":
            self.environments["local"] = {"id": "local", "kind": "local", "name": "Linux"}
        self.environments.update(_read(root / "environments.json", {}))
        if sys.platform != "linux":
            self.environments.pop("local", None)
        self.templates = _read(root / "templates.json", {})
        self.settings = _read(root / "settings.json", {"language": "zh", "environment": "demo"})
        self.first_launch = not (root / "settings.json").exists() and not (
            self.templates or any(row["kind"] == "ssh" for row in self.environments.values())
        )
        if self.settings["environment"] not in self.environments:
            self.settings["environment"] = "demo"
            self.first_launch = True

    def add_host(self, name, host, port=None, *, temporary=False):
        """Use in-memory profiles while testing a connection. Save on wizard completion."""
        if not name.strip() or len(name) > 100 or not HOST.fullmatch(host):
            raise ValueError("Enter a display name and SSH host or alias")
        if port is not None and (type(port) is not int or not 1 <= port <= 65535):
            raise ValueError("Invalid SSH port")
        with self.lock:
            uid = uuid4().hex
            entry = {"id": uid, "name": name.strip(), "kind": "ssh", "host": host}
            if port is not None:
                entry["port"] = port
            if temporary:
                entry["temporary"] = True
                self.environments = {**self.environments, uid: entry}
            else:
                self._save_hosts({**self.environments, uid: entry})
            return entry

    def _save_hosts(self, hosts):
        _write(
            self.root / "environments.json",
            {
                uid: value
                for uid, value in hosts.items()
                if not value.get("temporary")
                and (value["kind"] == "ssh" or "defaults" in value or "directory" in value or "recent_slurm" in value)
            },
        )
        self.environments = hosts

    def configure(self, uid, *, directory=None, defaults=None, saved_mode=None):
        """Persist only a verified directory or scheduler defaults on a real host."""
        with self.lock:
            entry = self.environments[uid].copy()
            if entry["kind"] == "demo":
                raise ValueError("Select a real environment")
            if directory is not None:
                entry["directory"] = directory
            if defaults is not None:
                recent = entry.get("recent_slurm", {}).copy()
                previous = _slurm_defaults(entry.get("defaults", {}))
                for mode, key in (("cpu", "slurm"), ("gpu", "gpu_slurm")):
                    if key in defaults:
                        _validate_slurm(defaults[key])
                        if mode == saved_mode or previous.get(key, {}) != defaults[key]:
                            recent.pop(mode, None)
                if "recent_slurm" in entry:
                    entry["recent_slurm"] = recent
                entry["defaults"] = defaults
                entry.pop("temporary", None)
            self._save_hosts({**self.environments, uid: entry})
            return entry

    def remember_slurm(self, uid: str, options: dict) -> None:
        """Record only the routing and generic resources used for this successful allocation."""
        selection = {k: options[k] for k in ("partition", "account", "gres") if options.get(k)}
        _validate_slurm(selection)
        mode = "gpu" if any(item.startswith("gpu:") for item in selection.get("gres", "").split(",")) else "cpu"
        with self.lock:
            entry = self.environments.get(uid)
            if not entry or entry.get("temporary") or entry["kind"] == "demo":
                return
            recent = entry.get("recent_slurm", {})
            if recent.get(mode) != selection:
                updated = {**entry, "recent_slurm": {**recent, mode: selection}}
                self._save_hosts({**self.environments, uid: updated})

    def remove_host(self, uid):
        with self.lock:
            if self.environments[uid]["kind"] != "ssh":
                raise ValueError("Only SSH registrations can be removed")
            if self.settings["environment"] == uid:
                self.update(self.settings["language"], "demo")
            self._save_hosts({key: value for key, value in self.environments.items() if key != uid})

    def update(
        self,
        language,
        environment,
        *,
        theme: str | None = None,
        pinned: dict | None = None,
        auto_connect: bool | None = None,
        auto_reconnect: bool | None = None,
    ):
        """Persist appearance with local preferences, preserving older clients' two-field requests."""
        with self.lock:
            host = self.environments.get(environment)
            if language not in {"en", "zh"} or host is None or host.get("temporary"):
                raise ValueError("Invalid language or computing environment")
            settings = {"language": language, "environment": environment}
            for key, value in (("auto_connect", auto_connect), ("auto_reconnect", auto_reconnect)):
                if value is not None:
                    settings[key] = value
                elif key in self.settings:
                    settings[key] = self.settings[key]
            previous = self.settings.get("pinned")
            if pinned is None and isinstance(previous, dict):
                pinned = previous
            if pinned is not None:
                settings["pinned"] = pinned
            if theme is None:
                theme = self.settings.get("theme")
            if theme is not None:
                if theme not in {"light", "dark"}:
                    raise ValueError("Invalid display theme")
                settings["theme"] = theme
            _write(self.root / "settings.json", settings)
            self.settings = settings
            self.first_launch = False

    def experiment_draft(self, uid, data=None):
        """Keep incomplete forms local, separate from validated templates and run IDs."""
        with self.lock:
            host = self.environments[uid]
            if host.get("temporary") or host["kind"] == "demo":
                raise ValueError("Choose a saved computing environment")
            path = self.root / "drafts.json"
            if path.is_symlink():
                raise ValueError("Unsafe draft storage")
            drafts = _read(path, {})
            key = json.dumps([uid, host.get("directory", "")])
            if data is not None:
                if data:
                    drafts[key] = data
                else:
                    drafts.pop(key, None)
                _write(path, drafts)
            return drafts.get(key)

    def template(self, name, value):
        with self.lock:
            if not name.strip() or len(name) > 120 or not name.isprintable():
                raise ValueError("Invalid template name")
            templates = self.templates.copy()
            if value is None:
                del templates[name]
            else:
                templates[name] = value
            _write(self.root / "templates.json", templates)
            self.templates = templates


class Diagnostics:
    """Log identifiers and exception classes only. Never log request bodies, paths or headers."""

    def __init__(self, root: Path):
        self.folder = root / "logs"
        self.folder.mkdir(mode=0o700, exist_ok=True)
        self.logger = logging.Logger("cryox.client")
        self.paths = [self.folder / ("client.jsonl" + (f".{i}" if i else "")) for i in range(5)]
        if any(path.is_symlink() for path in self.paths):
            raise ValueError("Diagnostic logs cannot be symlinks")
        self.handler = RotatingFileHandler(
            self.paths[0], maxBytes=2_000_000, backupCount=4, encoding="utf-8", delay=True
        )
        self.logger.addHandler(self.handler)
        self._expire()

    def _expire(self):
        cutoff = (datetime.now(UTC) - timedelta(days=30)).isoformat()
        self.handler.acquire()
        try:
            for path in self.paths:
                if not path.is_file() or path.is_symlink():
                    continue
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
                keep = []
                for line in lines:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(event, dict) and str(event.get("time", "")) >= cutoff:
                        keep.append(line)
                if len(lines) == len(keep):
                    continue
                if path == self.paths[0] and self.handler.stream is not None:
                    self.handler.stream.close()
                    self.handler.stream = None
                if keep:
                    path.write_text("".join(keep), encoding="utf-8")
                else:
                    path.unlink()
            self.last_cleanup = datetime.now(UTC).date()
        finally:
            self.handler.release()

    def log(self, operation, environment=None, experiment=None, error=None):
        """Write a bounded structured diagnostic event; free-form exceptions stay on screen."""
        if datetime.now(UTC).date() != self.last_cleanup:
            self._expire()
        level = logging.ERROR if error else logging.INFO
        self.logger.log(
            level,
            json.dumps(
                {
                    "time": utc(),
                    "level": logging.getLevelName(level),
                    "module": "client",
                    "request": uuid4().hex,
                    "operation": operation,
                    "environment": environment if re.fullmatch("demo|local|[a-f0-9]{32}", environment or "") else None,
                    "experiment": experiment if re.fullmatch("[a-f0-9]{32}", experiment or "") else None,
                    "result": type(error).__name__ if error else "ok",
                }
            ),
        )

    def preview(self, level="", experiment="", since=""):
        """The downloadable report contains only the records shown in the preview."""
        events = []
        cutoff = max((datetime.now(UTC) - timedelta(days=30)).isoformat(), since)
        for path in reversed(self.paths):
            if not path.is_file() or path.is_symlink():
                continue
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if (
                    isinstance(row, dict)
                    and str(row.get("time", "")) >= cutoff
                    and (not level or row.get("level") == level)
                    and (not experiment or row.get("experiment") == experiment)
                ):
                    keys = ("time", "level", "module", "request", "operation", "environment", "experiment", "result")
                    events.append({key: row.get(key) for key in keys})
        return {"system": platform.system(), "client": __version__, "protocol": PROTOCOL, "events": events[-300:]}
