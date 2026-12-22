"""Inspect known generator project layouts without running their Python or fetching weights."""

import hashlib
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

from cryoxplorer.agent.generators import trusted_python
from cryoxplorer.agent.model_discovery import OFFICIAL_FOLDERS, first_complete_model, model_folder, resource_path
from cryoxplorer.agent.node import python_environments
from cryoxplorer.generation.deep_resources import EXTERNAL
from cryoxplorer.generation.models import MODELS
from cryoxplorer.store import digest

# Historical runs pin the generator modules by file digest. Keep detection separate
# and test these revisions against the values passed to the runtime normalizers.
SOURCE_COMMITS = {
    "mattergen": "92423660a8bd70e83679086e88f88596d484dc16",
    "crystalflow": "9c25ff0245d787efd87c9d1d797a8968443608cc",
}


def source_revision(source: Path) -> str:
    """Check the local checkout only, never treating a parent repository as the project."""
    git = resource_path(str(source / ".git"))
    if not git.exists():
        raise FileNotFoundError("Missing .git")
    try:
        result = subprocess.run(
            ["git", "--no-optional-locks", "-C", str(source), "rev-parse", "--verify", "HEAD"],
            capture_output=True,
            env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            text=True,
            timeout=5,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise ValueError("Timed out checking the source revision") from error
    if result.returncode:
        raise ValueError("Cannot verify the local Git checkout")
    return result.stdout.strip()


def _source(kind: str, source: Path) -> str:
    relative = "mattergen/common/utils/globals.py" if kind == "mattergen" else "diffcsp"
    path = resource_path(str(source / relative))
    if not (path.is_file() if kind == "mattergen" else path.is_dir()):
        raise FileNotFoundError(relative)
    if not os.access(path, os.R_OK) or (kind == "mattergen" and not path.stat().st_size):
        raise ValueError(f"Empty or unreadable project file: {relative}")
    actual = source_revision(source)
    if actual != SOURCE_COMMITS[kind]:
        raise ValueError(f"Unsupported source revision: {actual}")
    return actual


def _interpreter(directory: Path) -> Path:
    resource_path(str(directory))
    if directory.resolve() == Path(sys.prefix).resolve():
        raise ValueError("Select an independent environment")
    python = directory / "bin/python"
    trusted_python(str(python))
    return python


def _connector(kind: str, environment: Path) -> list:
    """Compare the installed connector pair in a single site-packages without importing Python."""
    lib = resource_path(str(environment / "lib"))
    names = (f"cryox_{kind}.py", "cryox_cells.py")
    sites = []
    for folder in lib.glob("python3.*/site-packages"):
        resource_path(str(folder))
        if any((folder / name).exists() for name in names):
            sites.append(folder)
    if not sites:
        raise FileNotFoundError(names[0])
    if len(sites) != 1:
        raise ValueError("Multiple Python installations in this environment")
    identities = []
    for name in names:
        path = resource_path(str(sites[0] / name))
        if not path.is_file():
            raise FileNotFoundError(name)
        info = path.stat()
        reference = EXTERNAL / name
        if info.st_size != reference.stat().st_size or digest(path) != digest(reference):
            raise ValueError(f"Mismatched connector: {name}")
        identities.append([name, info.st_dev, info.st_ino, info.st_ctime_ns])
    return identities


def project_identity(kind: str, paths: dict) -> dict:
    """Bind a new project preview to the checked revision, interpreter and connector files."""
    environment = Path(paths["environment"]).expanduser()
    _interpreter(environment)
    return {
        "commit": _source(kind, resource_path(paths["source_root"])),
        "connector": _connector(kind, environment),
    }


def check_inventory(path: Path) -> str:
    """Validate a bounded package inventory and return the identity of the bytes we read."""
    resource_path(str(path))
    if path.suffix != ".json":
        raise ValueError("Select the environment inventory JSON")
    if not path.is_file():
        raise FileNotFoundError(f"Missing environment_file: {path}")
    limit = 4 * 1024**2
    with path.open("rb") as stream:
        contents = stream.read(limit + 1)
    if len(contents) > limit:
        raise ValueError("Inventory exceeds 4 MiB")
    inventory = json.loads(contents.decode("utf-8"))
    versions = inventory.get("versions") if isinstance(inventory, dict) else None
    if (
        not isinstance(versions, dict)
        or not versions
        or not all(isinstance(k, str) and (v is None or isinstance(v, str)) for k, v in versions.items())
    ):
        raise ValueError("Inventory needs a nonempty versions mapping")
    return hashlib.sha256(contents).hexdigest()


def _check(function, *args):
    """Keep unrelated results visible even when one prerequisite is missing."""
    try:
        function(*args)
    except FileNotFoundError as error:
        return {"state": "missing", "reason": str(error)}
    except (OSError, ValueError) as error:
        return {"state": "invalid", "reason": str(error)}
    return {"state": "ready"}


def _environments(kind: str, source: Path, matches: list[dict]) -> list[Path]:
    """Prefer the project's own registration, then a single conventionally named environment."""
    candidates = [Path(item["paths"]["environment"]) for item in matches]
    known = [
        source / ".venv",
        *(Path(p).expanduser() for p in python_environments() if Path(p).name.lower().lstrip(".") == kind),
    ]
    for group in (candidates, known):
        valid = [p for p in dict.fromkeys(group) if _check(_interpreter, p)["state"] == "ready"]
        if valid:
            return valid
    return []


def _inventory(manual: str, environment: Path, entries: list[dict]) -> tuple[Path, dict]:
    if manual:
        path = Path(manual).expanduser()
        return path, _check(check_inventory, path)
    paths = [
        Path(item["paths"]["environment_file"]) for item in entries if item["paths"]["environment"] == str(environment)
    ]
    paths.append(environment / "inventory.json")
    for path in dict.fromkeys(paths):
        result = _check(check_inventory, path)
        if result["state"] == "ready":
            return path, result
    return paths[-1], _check(check_inventory, paths[-1])


def _models(kind: str, source: Path, manual: str, matches: list[dict]):
    """Respect explicit and registered locations before considering the two project layouts."""
    official = source / OFFICIAL_FOLDERS[kind]
    paths = {}
    rows = []
    for model in MODELS[kind]:
        candidates = [Path(manual).expanduser() / model] if manual else []
        for entry in matches:
            if entry["mode"] == "shared":
                candidates.append(model_folder(entry, model))
                candidates.append(Path(entry["paths"]["model_root"]) / model)
            elif Path(entry["paths"]["model_dir"]).name == model:
                candidates.append(Path(entry["paths"]["model_dir"]))
        candidates.extend((official / model, source / "model" / model))
        row = first_complete_model(kind, model, candidates)
        row.pop("signatures", None)
        if row["status"] == "ready":
            paths[model] = row["model_dir"]
        rows.append(row)
    roots = Counter(str(Path(p).parent) for p in paths.values())
    root = str(Path(manual).expanduser()) if manual else (roots.most_common(1)[0][0] if roots else str(official))
    return root, paths, rows


def discover_project(data: dict, entries: list[dict]) -> dict:
    """Resolve a project for the setup dialog. No registration, file creation or network access."""
    kind = data.get("kind")
    if (
        not isinstance(kind, str)
        or kind not in OFFICIAL_FOLDERS
        or set(data) - {"kind", "source_root", "environment", "environment_file", "model_root"}
        or not all(isinstance(value, str) for value in data.values())
    ):
        raise ValueError("Invalid generator project request")
    source = resource_path(data.get("source_root"))
    for key in ("environment", "environment_file", "model_root"):
        if data.get(key):
            resource_path(data[key])
    family = [e for e in entries if e["kind"] == kind]
    matches = [e for e in family if e["paths"]["source_root"] == str(source)]
    checks = {"source_root": {**_check(_source, kind, source), "expected": SOURCE_COMMITS[kind]}}
    paths = {"source_root": str(source)}
    options = [] if data.get("environment") else _environments(kind, source, matches)
    environment = (
        Path(data["environment"]).expanduser()
        if data.get("environment")
        else (options[0] if len(options) == 1 else None)
    )
    if environment:
        paths["environment"] = str(environment)
        matches.sort(key=lambda item: item["paths"]["environment"] != str(environment))
        checks["environment"] = _check(_interpreter, environment)
        checks["adapter"] = (
            _check(_connector, kind, environment) if checks["environment"]["state"] == "ready" else {"state": "unknown"}
        )
        inventory, checks["environment_file"] = _inventory(data.get("environment_file", ""), environment, family)
        paths["environment_file"] = str(inventory)
    else:
        checks.update(
            environment={"state": "missing", "reason": "ambiguous" if options else "not_found"},
            adapter={"state": "unknown"},
            environment_file={"state": "unknown"},
        )
    root, locations, models = _models(kind, source, data.get("model_root", ""), matches)
    paths["model_root"] = root
    if data.get("model_root") and not Path(root).is_dir():
        checks["model_root"] = {"state": "missing", "reason": "Missing model_root"}
    elif not locations:
        checks["model_root"] = {"state": "missing", "reason": "No verified models"}
    else:
        checks["model_root"] = {"state": "ready"}
    return {
        "paths": paths,
        "model_dirs": locations,
        "models": models,
        "checks": checks,
        "interpreters": [str(path) for path in options],
    }
