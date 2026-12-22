"""Import selected CryoXplorer client preferences into a separate MATCSG data directory."""

import json
import os
import re
import stat
import tempfile
from pathlib import Path

from pydantic import ValidationError

from matcsg_client.api.models import Defaults, Host, PreferencesRequest, Template
from matcsg_client.connections import HOST
from matcsg_client.settings import _validate_slurm, _write

FILES = ("environments.json", "settings.json", "templates.json")


def _check_path(path: Path, *, directory: bool) -> None:
    """Reject redirected paths, special files and shared write access before reading any content."""
    if ".." in path.parts or any(p.is_symlink() or p.is_junction() for p in (path, *path.parents)):
        raise ValueError(f"Use a direct path without links or parent traversal: {path}")
    info = path.lstat()
    if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise ValueError(f"Unexpected migration path type: {path}")
    if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o022):
        raise PermissionError(f"Use a private, user-owned path: {path}")


def _connections(data: dict) -> dict:
    """Keep permanent host registrations and scheduler settings, never executable directories."""
    result = {}
    for uid, item in data.items():
        if not isinstance(item, dict) or item.get("id") != uid:
            raise ValueError("Invalid connection registration")
        if item.get("temporary") or uid == "demo":
            continue
        entry = {"id": uid, "kind": item.get("kind"), "name": item.get("name")}
        if uid == "local" and entry["kind"] == "local":
            entry["name"] = "Linux"
        elif entry["kind"] == "ssh" and re.fullmatch("[0-9a-f]{32}", uid):
            host = Host.model_validate({key: item.get(key) for key in ("name", "host", "port")})
            if not host.name.strip() or len(host.name) > 100 or not HOST.fullmatch(host.host):
                raise ValueError("Invalid SSH registration")
            entry.update(host=host.host, port=host.port)
        else:
            raise ValueError("Invalid connection identity")
        if "defaults" in item:
            defaults = Defaults.model_validate(item["defaults"])
            _validate_slurm(dict(defaults.slurm))
            _validate_slurm(dict(defaults.gpu_slurm or {}))
            entry["defaults"] = defaults.model_dump(exclude_none=True, exclude={"saved_mode"})
        result[uid] = entry
    return result


def _validated(name: str, data: dict) -> dict:
    """Whitelist persisted preferences and validate templates with the same models as the local API."""
    if name == "environments.json":
        return _connections(data)
    if name == "settings.json":
        settings = PreferencesRequest.model_validate(
            {key: data[key] for key in ("language", "environment", "theme", "pinned") if key in data}
        )
        # Reconnection requires the user to verify the new executable on each computing host.
        return {**settings.model_dump(exclude_none=True), "auto_connect": False, "auto_reconnect": False}
    templates = {}
    for label, value in data.items():
        if not label.strip() or len(label) > 120 or not label.isprintable() or not isinstance(value, dict):
            raise ValueError("Invalid template name or content")
        template = Template.model_validate({"name": label, "value": value})
        templates[label] = template.model_dump(exclude_none=True)["value"]
    return templates


def migrate(source: Path, destination: Path, *, apply: bool = False) -> list[str]:
    """Preview by default. Validate the whole set before publishing files without overwriting existing data."""
    source = source.expanduser().absolute()
    destination = destination.expanduser().absolute()
    _check_path(source, directory=True)
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError("Choose separate, non-overlapping client directories")
    if destination.exists() or destination.is_symlink():
        _check_path(destination, directory=True)
    else:
        parent = next(p for p in destination.parents if p.exists() or p.is_symlink())
        _check_path(parent, directory=True)
        if ".." in destination.parts:
            raise ValueError("Use a direct destination path")
    files = {}
    for name in FILES:
        path = source / name
        if not path.exists() and not path.is_symlink():
            continue
        _check_path(path, directory=False)
        target = destination / name
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"Refusing to overwrite {target}")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Expected a JSON object in {name}")
        try:
            files[name] = _validated(name, data)
        except ValidationError:
            raise ValueError(f"Invalid client preferences in {name}") from None
    if not files:
        raise ValueError("No saved client preferences found")
    settings = files.get("settings.json")
    if settings and settings["environment"] not in {"local", "demo", *files.get("environments.json", {})}:
        settings["environment"] = "demo"
    if apply:
        destination.mkdir(parents=True, mode=0o700, exist_ok=True)
        _check_path(destination, directory=True)
        with tempfile.TemporaryDirectory(dir=destination) as folder:
            for name, data in files.items():
                _write(Path(folder) / name, data)
            for name in files:
                os.link(Path(folder) / name, destination / name)
    return list(files)
