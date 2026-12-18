"""User-confirmed, additive workbench resources kept apart from site policy and experiments."""

import hashlib
import json
import os
import stat
import sys
from dataclasses import replace
from pathlib import Path

from cryoxplorer.agent.generators import EXTERNAL
from cryoxplorer.agent.node import _entry, python_environments
from cryoxplorer.agent.resources import Resources, check_files
from cryoxplorer.agent.storage import prepare_index
from cryoxplorer.generation.tcsp.config import TCSP_PATHS
from cryoxplorer.locking import file_lock
from cryoxplorer.paths import contains_symlink
from cryoxplorer.relaxation.config import PRESETS
from cryoxplorer.store import canonical, component, write_json

MODES = {"mattergen": ("chemical_system", "unconditional"), "crystalflow": ("formula", "unconditional")}
FIELDS = {
    "model": {"model"},
    "tcsp": {"resource_root", *TCSP_PATHS},
    **{name: {"environment", "source_root", "model_dir", "environment_file"} for name in EXTERNAL},
}


def _read(resources):
    path = resources.workspace / ".cryoxplorer" / "resources.json"
    check_files(path)
    if not path.exists():
        return {}
    for part in (resources.workspace, path.parent, path):
        info = part.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise PermissionError("Untrusted resource registry")
    if path.stat().st_nlink != 1 or path.stat().st_size > 4 * 1024**2:
        raise ValueError("Invalid resource registry")
    saved = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(saved, dict):
        raise ValueError("Invalid resource registry")
    for key, item in saved.items():
        if (
            not isinstance(item, dict)
            or item.get("name") != component(key)
            or item.get("kind") not in FIELDS
            or not isinstance(item.get("paths"), dict)
            or item["paths"].keys() - FIELDS[item["kind"]]
        ):
            raise ValueError("Invalid resource registration")
    return saved


def _config(item):
    paths = item["paths"]
    if item["kind"] == "tcsp":
        return dict(paths)
    return {
        "source_root": paths["source_root"],
        "model_dir": paths["model_dir"],
        "environment_file": paths["environment_file"],
        "runtime": {"device": "cuda", "python": str(Path(paths["environment"]) / "bin/python")},
    }


def merged(resources: Resources) -> Resources:
    """Combine site and user registrations without changing the configured policy."""
    models, profiles = resources.models.copy(), resources.profiles.copy()
    backends = resources.model_backends.copy()
    for name, item in _read(resources).items():
        if item["kind"] == "model":
            if name in models:
                raise ValueError(f"Duplicate model registration: {name}")
            models[name] = Path(item["paths"]["model"])
            backends[name] = item["mode"]
        else:
            if name in profiles:
                raise ValueError(f"Duplicate generation profile: {name}")
            profiles[name] = {
                "generator": item["kind"],
                "mode": item["mode"],
                "config": _config(item),
                "kind": "task" if item["kind"] in EXTERNAL else "formula",
            }
    return replace(resources, models=models, profiles=profiles, model_backends=backends)


def _path(value):
    if not isinstance(value, str) or not value.startswith(("/", "~/")) or not value.isprintable() or len(value) > 4096:
        raise ValueError("Enter an absolute path or ~/path on the computing host")
    path = Path(value).expanduser()
    if ".." in path.parts or contains_symlink(path) or path == Path("/"):
        raise ValueError("Use a real resource path without traversal or symbolic links")
    for part in (path, *path.parents):
        if not part.exists():
            continue
        info = part.stat()
        if info.st_uid not in {os.getuid(), 0} or (
            info.st_mode & 0o022 and not (stat.S_ISDIR(info.st_mode) and info.st_mode & stat.S_ISVTX)
        ):
            raise PermissionError("Use resources owned by you or root without shared write permissions")
    return path


def _validate(item):
    """Check the fixed resource layout without executing commands or loading models."""
    kind, paths, mode = item["kind"], item["paths"], item["mode"]
    if kind not in FIELDS or not isinstance(paths, dict) or paths.keys() - FIELDS[kind]:
        raise ValueError("Invalid registration fields")
    mandatory = {"resource_root"} if kind == "tcsp" else FIELDS[kind]
    if not mandatory.issubset(paths):
        raise ValueError("Missing fields: " + ", ".join(sorted(mandatory - paths.keys())))
    if kind == "model":
        if mode not in PRESETS:
            raise ValueError("Select a supported relaxation backend")
        model = _path(paths["model"])
        if model.suffix.lower() not in {".model", ".pt", ".pth", ".ckpt"}:
            raise ValueError("Select a trusted model checkpoint")
        required = {"model": model}
        folders = {}
    elif kind == "tcsp":
        if mode != "formula":
            raise ValueError("TCSP requires formula mode")
        root = _path(paths["resource_root"])
        required = {}
        folders = {"resource_root": root}
        for key, relative in TCSP_PATHS.items():
            path = _path(paths.get(key, str(root / relative)))
            (required if key in {"database", "embeddings"} else folders)[key] = path
        required["vocab"] = folders["tokenizer_dir"] / "vocab.txt"
        model = folders["model_dir"]
        required["config"] = model / "config.json"
        required["checkpoint"] = model / (
            "model.safetensors" if (model / "model.safetensors").exists() else "pytorch_model.bin"
        )
    else:
        if mode not in MODES[kind]:
            raise ValueError("Invalid model mode")
        folders = {key: _path(paths[key]) for key in ("environment", "source_root", "model_dir")}
        required = {"environment_file": _path(paths["environment_file"])}
        if required["environment_file"].suffix != ".json":
            raise ValueError("Select the environment inventory JSON")
        root = folders["source_root"]
        model = folders["model_dir"]
        if kind == "mattergen":
            if model.name != ("chemical_system" if mode == "chemical_system" else "mattergen_base"):
                raise ValueError("MatterGen checkpoint and mode do not match")
            required.update(
                source=root / "mattergen/common/utils/globals.py",
                config=model / "config.yaml",
                checkpoint=model / "checkpoints/last.ckpt",
            )
        else:
            folders["diffcsp"] = root / "diffcsp"
            checkpoints = list(model.glob("*.ckpt"))
            if len(checkpoints) != 1:
                raise ValueError("CrystalFlow requires exactly one checkpoint")
            required["checkpoint"] = checkpoints[0]
            for filename in ("hparams.yaml", "lattice_scaler.pt", "prop_scalers.pt", "prop_scaler.pt"):
                required[filename] = model / filename
    signatures = {}
    for key, path in {**folders, **required}.items():
        _path(str(path))
        if not (path.is_dir() if key in folders else path.is_file() and path.stat().st_size) or not os.access(
            path, os.R_OK
        ):
            raise ValueError(f"Missing or unreadable {key}: {path}")
        info = path.stat()
        signatures[key] = [info.st_ino, info.st_size, info.st_mtime_ns]
        if key in {"checkpoint", "model"}:
            with path.open("rb") as stream:
                if stream.read(128).startswith(b"version https://git-lfs"):
                    raise ValueError("Download the actual model weights instead of an LFS pointer")
    if kind in EXTERNAL:
        if folders["environment"].resolve() == Path(sys.prefix).resolve():
            raise ValueError("Select an independent environment")
        python = _entry(paths["environment"], "python")
        info = Path(python).stat()
        signatures["python"] = [info.st_ino, info.st_size, info.st_mtime_ns]
        file = required["environment_file"]
        if file.stat().st_size > 4 * 1024**2:
            raise ValueError("Inventory exceeds 4 MiB")
        inventory = json.loads(file.read_text())
        versions = inventory.get("versions") if isinstance(inventory, dict) else None
        if (
            not isinstance(versions, dict)
            or not versions
            or not all(isinstance(k, str) and (v is None or isinstance(v, str)) for k, v in versions.items())
        ):
            raise ValueError("Inventory needs a nonempty versions mapping")
    return signatures


def handle(resources: Resources, op, data):
    """Preview before a locked append. A changed registry or changed files expire the preview."""
    saved = _read(resources)
    if op == "registrations":
        return {"entries": list(saved.values()), "interpreters": python_environments()}
    if op not in {"registration_preview", "registration_save"} or set(data) - {"entry", "preview", "confirmed"}:
        raise ValueError("Unknown registration operation")
    entry = data["entry"]
    if not isinstance(entry, dict) or set(entry) != {"name", "kind", "mode", "paths"}:
        raise ValueError("Invalid registration")
    name = component(entry["name"])
    if len(name) > 100 or name in saved or name in resources.profiles or name in resources.models:
        raise ValueError("Choose a new short registration name")
    signatures = _validate(entry)
    entry = {**entry, "paths": {k: str(Path(v).expanduser()) for k, v in entry["paths"].items()}}
    token = hashlib.sha256(canonical([entry, saved, signatures, str(resources.workspace)]).encode()).hexdigest()
    if op == "registration_preview":
        return {"entry": entry, "preview": token, "checked": list(signatures)}
    if data.get("confirmed") is not True or token != data.get("preview"):
        raise ValueError("Confirm a fresh registration preview")
    index = prepare_index(resources)
    lock = index / "resources.lock"
    check_files(lock)
    with file_lock(lock):
        if saved != _read(resources) or _validate(entry) != signatures:
            raise ValueError("Resource registration changed. Preview again.")
        saved[name] = entry
        if len(canonical(saved).encode()) > 3 * 1024**2:
            raise ValueError("Resource registry is full")
        write_json(index / "resources.json", saved)
    return entry
