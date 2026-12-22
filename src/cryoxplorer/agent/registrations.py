"""User-confirmed, additive workbench resources kept apart from site policy and experiments."""

import hashlib
import json
import os
import sys
from dataclasses import replace
from pathlib import Path

from cryoxplorer.agent.generators import EXTERNAL
from cryoxplorer.agent.model_discovery import discover_models, model_folder, resource_path
from cryoxplorer.agent.node import _entry, python_environments
from cryoxplorer.agent.project_discovery import check_inventory, discover_project, project_identity
from cryoxplorer.agent.resources import Resources, check_files
from cryoxplorer.agent.storage import prepare_index
from cryoxplorer.generation.models import MODELS, profile_model
from cryoxplorer.generation.registry import GENERATORS
from cryoxplorer.generation.tcsp.config import TCSP_PATHS
from cryoxplorer.locking import file_lock
from cryoxplorer.relaxation.config import PRESETS
from cryoxplorer.store import canonical, component, write_json

FIELDS = {
    "model": {"model"},
    "tcsp": {"resource_root", *TCSP_PATHS},
    **{name: {"environment", "source_root", "model_dir", "environment_file"} for name in EXTERNAL},
}


SHARED_FIELDS = {"environment", "source_root", "model_root", "environment_file"}
SHARED_FILE = "generator_profiles.json"


def _model_dirs(item):
    """Allow only explicit folders for model IDs supported by this generator."""
    if "model_dirs" not in item:
        return {}
    bindings = item["model_dirs"]
    if (
        item["mode"] != "shared"
        or item["kind"] not in EXTERNAL
        or not isinstance(bindings, dict)
        or not bindings.keys() <= MODELS[item["kind"]].keys()
    ):
        raise ValueError("Invalid model directories")
    for model, value in bindings.items():
        if (
            not isinstance(value, str)
            or not value.startswith(("/", "~/"))
            or ".." in Path(value).parts
            or Path(value).name != model
            or len(value) > 4096
            or not value.isprintable()
        ):
            raise ValueError(f"Invalid directory for {model}")
    return bindings


def _read(resources, *, shared=False):
    path = resources.workspace / ".cryoxplorer" / (SHARED_FILE if shared else "resources.json")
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
            or not isinstance(item.get("kind"), str)
            or item["kind"] not in FIELDS
            or not isinstance(item.get("mode"), str)
            or (item["mode"] == "shared") != shared
            or not isinstance(item.get("paths"), dict)
            or not all(isinstance(value, str) for value in item["paths"].values())
            or (shared and item["kind"] not in EXTERNAL)
        ):
            raise ValueError("Invalid resource registration")
        fields = SHARED_FIELDS if shared else FIELDS[item["kind"]]
        required = {"resource_root"} if item["kind"] == "tcsp" else fields
        if not required <= item["paths"].keys() <= fields:
            raise ValueError("Invalid resource registration")
        _model_dirs(item)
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


def _bindings(entry):
    """Derive stable execution keys without storing a registration per checkpoint."""
    common = {k: v for k, v in entry["paths"].items() if k != "model_root"}
    for model, (mode, _) in MODELS[entry["kind"]].items():
        paths = {**common, "model_dir": str(model_folder(entry, model))}
        yield f"{entry['name']}({model})", {**entry, "mode": mode, "paths": paths}


def _aliases(saved, shared):
    """A legacy alias must match every field, including interpreter, mode and checkpoint."""
    targets = {}
    for entry in shared.values():
        for key, binding in _bindings(entry):
            targets[canonical([binding["kind"], binding["mode"], binding["paths"]])] = key
    return {
        name: target
        for name, entry in saved.items()
        if (target := targets.get(canonical([entry["kind"], entry["mode"], entry["paths"]])))
    }


def merged(resources: Resources, *, discover=False, selected=None) -> Resources:
    """Only scan all weights for the catalog. Resolve the selected model before preflight."""
    models, profiles = resources.models.copy(), resources.profiles.copy()
    backends = resources.model_backends.copy()
    saved, shared = _read(resources), _read(resources, shared=True)
    aliases = _aliases(saved, shared)
    if isinstance(selected, str):
        selected = aliases.get(selected, selected)
    for name, item in saved.items():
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
            if name in aliases:
                profiles[name]["alias_for"] = aliases[name]
    for name, item in shared.items():
        checks = {}
        only = next((model for model in MODELS[item["kind"]] if f"{name}({model})" == selected), None)
        if discover or only:
            try:
                if discover:
                    _validate(item, catalog=True)
                    if "model_dirs" in item:
                        project_identity(item["kind"], item["paths"])
                checks = {r["model_id"]: r for r in discover_models(item, refresh=True, only=only)}
            except (OSError, ValueError) as error:
                checks = {k: {"status": "invalid", "reason": str(error)} for k in MODELS[item["kind"]]}
        for key, binding in _bindings(item):
            if key in profiles:
                raise ValueError(f"Duplicate generation profile: {key}")
            model = Path(binding["paths"]["model_dir"]).name
            check = checks.get(model, {})
            names = [alias for alias, target in aliases.items() if target == key]
            if check.get("status") == "ready":
                binding["paths"]["model_dir"] = check["model_dir"]
                for alias in names:
                    profiles[alias]["config"]["model_dir"] = check["model_dir"]
            profiles[key] = {
                "generator": item["kind"],
                "mode": binding["mode"],
                "config": _config(binding),
                "kind": "task",
                "shared_name": name,
                "aliases": names,
                "model_status": check.get("status"),
                "reason": check.get("reason", ""),
            }
    return replace(resources, models=models, profiles=profiles, model_backends=backends)


def _validate(item, *, catalog=False):
    """Check the fixed resource layout without executing commands or loading models."""
    kind, paths, mode = item["kind"], item["paths"], item["mode"]
    if not isinstance(kind, str) or not isinstance(mode, str):
        raise ValueError("Invalid registration fields")
    shared = kind in EXTERNAL and mode == "shared"
    fields = SHARED_FIELDS if shared else FIELDS.get(kind, set())
    if kind not in FIELDS or not isinstance(paths, dict) or paths.keys() - fields:
        raise ValueError("Invalid registration fields")
    mandatory = {"resource_root"} if kind == "tcsp" else fields
    if not mandatory.issubset(paths):
        raise ValueError("Missing fields: " + ", ".join(sorted(mandatory - paths.keys())))
    if kind == "model":
        if mode not in PRESETS:
            raise ValueError("Select a supported relaxation backend")
        model = resource_path(paths["model"])
        if model.suffix.lower() not in {".model", ".pt", ".pth", ".ckpt"}:
            raise ValueError("Select a trusted model checkpoint")
        required = {"model": model}
        folders = {}
    elif kind == "tcsp":
        if mode != "formula":
            raise ValueError("TCSP requires formula mode")
        root = resource_path(paths["resource_root"])
        required = {}
        folders = {"resource_root": root}
        for key, relative in TCSP_PATHS.items():
            path = resource_path(paths.get(key, str(root / relative)))
            (required if key in {"database", "embeddings"} else folders)[key] = path
        required["vocab"] = folders["tokenizer_dir"] / "vocab.txt"
        model = folders["model_dir"]
        required["config"] = model / "config.json"
        required["checkpoint"] = model / (
            "model.safetensors" if (model / "model.safetensors").exists() else "pytorch_model.bin"
        )
    else:
        if not shared and mode not in GENERATORS[kind].modes:
            raise ValueError("Invalid model mode")
        folders = {
            key: resource_path(paths[key])
            for key in ("environment", "source_root", "model_root" if shared else "model_dir")
            if not (catalog and key == "model_root")
        }
        required = {"environment_file": resource_path(paths["environment_file"])}
        if required["environment_file"].suffix != ".json":
            raise ValueError("Select the environment inventory JSON")
        root = folders["source_root"]
        if kind == "mattergen":
            required["source"] = root / "mattergen/common/utils/globals.py"
        else:
            folders["diffcsp"] = root / "diffcsp"
        if not shared:
            model = folders["model_dir"]
            profile_model(kind, mode, model)
            if kind == "mattergen":
                required.update(config=model / "config.yaml", checkpoint=model / "checkpoints/last.ckpt")
            else:
                checkpoints = list(model.glob("*.ckpt"))
                if len(checkpoints) != 1:
                    raise ValueError("CrystalFlow requires exactly one checkpoint")
                required["checkpoint"] = checkpoints[0]
                for filename in ("hparams.yaml", "lattice_scaler.pt", "prop_scalers.pt", "prop_scaler.pt"):
                    required[filename] = model / filename
    signatures = {}
    for key, path in {**folders, **required}.items():
        resource_path(str(path))
        if not (path.is_dir() if key in folders else path.is_file() and path.stat().st_size) or not os.access(
            path, os.R_OK
        ):
            raise ValueError(f"Missing or unreadable {key}: {path}")
        info = path.stat()
        signatures[key] = [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]
        if key in {"checkpoint", "model"}:
            with path.open("rb") as stream:
                if stream.read(128).startswith(b"version https://git-lfs"):
                    raise ValueError("Download the actual model weights instead of an LFS pointer")
    if kind in EXTERNAL:
        if folders["environment"].resolve() == Path(sys.prefix).resolve():
            raise ValueError("Select an independent environment")
        python = _entry(paths["environment"], "python")
        info = Path(python).stat()
        signatures["python"] = [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]
        signatures["inventory_sha256"] = check_inventory(required["environment_file"])
    return signatures


def _snapshot(entry):
    signatures = _validate(entry)
    if entry["mode"] == "shared":
        if "model_dirs" in entry:
            signatures["project"] = project_identity(entry["kind"], entry["paths"])
        signatures["models"] = discover_models(entry)
    return signatures


def handle(resources: Resources, op, data):
    """Bind consent to both registries, the workspace and the inspected file identities."""
    saved, shared = _read(resources), _read(resources, shared=True)
    if op == "registration_discover":
        return discover_project(data, [*shared.values(), *saved.values()])
    if op == "registrations":
        aliases = _aliases(saved, shared)
        entries = [e for name, e in saved.items() if name not in aliases]
        return {
            "entries": entries + list(shared.values()),
            "interpreters": python_environments(),
            "shared_profiles": True,
            "generator_project_discovery": True,
        }
    if op not in {"registration_preview", "registration_save"} or set(data) - {"entry", "preview", "confirmed"}:
        raise ValueError("Unknown registration operation")
    entry = data["entry"]
    if (
        not isinstance(entry, dict)
        or set(entry) - {"model_dirs"} != {"name", "kind", "mode", "paths"}
        or not isinstance(entry["kind"], str)
    ):
        raise ValueError("Invalid registration")
    if "model_dirs" in entry:
        entry = {**entry, "model_dirs": {k: str(resource_path(v)) for k, v in _model_dirs(entry).items()}}
    name = component(entry["name"])
    family = entry["mode"] == "shared"
    used = set(resources.profiles) | set(resources.models) | set(shared)
    used.update(key for item in shared.values() for key, _ in _bindings(item))
    if len(name) > 100 or name in used or (name in saved and not family):
        raise ValueError("Choose a new short registration name")
    signatures = _snapshot(entry)
    entry = {**entry, "paths": {k: str(Path(v).expanduser()) for k, v in entry["paths"].items()}}
    if family:
        if any(key in used or key in saved for key, _ in _bindings(entry)):
            raise ValueError("Choose a new short registration name")
        if name in saved and name not in _aliases(saved, {name: entry}):
            raise ValueError("Choose a new short registration name")
        if any(
            e["paths"] == entry["paths"]
            and e["kind"] == entry["kind"]
            and all(model_folder(e, model) == model_folder(entry, model) for model in MODELS[entry["kind"]])
            for e in shared.values()
        ):
            raise ValueError("These shared paths are already configured")
    token = hashlib.sha256(canonical([entry, saved, shared, signatures, str(resources.workspace)]).encode()).hexdigest()
    if op == "registration_preview":
        result = {"entry": entry, "preview": token, "checked": list(signatures)}
        if family:
            result["models"] = [{k: v for k, v in row.items() if k != "signatures"} for row in signatures["models"]]
        return result
    if data.get("confirmed") is not True or token != data.get("preview"):
        raise ValueError("Confirm a fresh registration preview")
    if family and not any(row["status"] == "ready" for row in signatures["models"]):
        raise ValueError("No verified model in model_root")
    index = prepare_index(resources)
    lock = index / "resources.lock"
    check_files(lock)
    with file_lock(lock):
        if saved != _read(resources) or shared != _read(resources, shared=True) or _snapshot(entry) != signatures:
            raise ValueError("Resource registration changed. Preview again.")
        target = shared if family else saved
        target[name] = entry
        if len(canonical(target).encode()) > 3 * 1024**2:
            raise ValueError("Resource registry is full")
        write_json(index / (SHARED_FILE if family else "resources.json"), target)
    return entry
