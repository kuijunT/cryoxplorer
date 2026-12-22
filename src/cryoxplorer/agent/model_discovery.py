"""Read-only identification of official checkpoints under a registered generator root."""

import os
import stat
from functools import lru_cache
from pathlib import Path

from cryoxplorer.generation.models import MODEL_FILES, MODELS, verify_model_files
from cryoxplorer.paths import contains_symlink
from cryoxplorer.store import digest

OFFICIAL_FOLDERS = {"mattergen": "checkpoints", "crystalflow": "ckpt-v1.0.0"}


def resource_path(value):
    """Require a trusted, non-symlink path on the computing host."""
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


def _signature(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or not info.st_size or not os.access(path, os.R_OK):
        raise ValueError(f"Empty or unreadable model file: {path.name}")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@lru_cache(maxsize=256)
def _catalog_digest(path: Path, signature: tuple) -> str:
    """Cache expensive catalog reads per agent. Job preflight always hashes its own inputs."""
    if path.suffix == ".ckpt":
        with path.open("rb") as stream:
            if stream.read(128).startswith(b"version https://git-lfs"):
                raise ValueError(f"Git LFS pointer: {path.name}")
    result = digest(path)
    if _signature(path) != signature:
        raise ValueError(f"File changed during verification: {path.name}")
    return result


def validate_shared_paths(config: dict, kind: str) -> None:
    """Recheck trusted paths on use. The planner independently hashes the selected model."""
    source = resource_path(config["source_root"])
    resource_path(str(source / ("mattergen/common/utils/globals.py" if kind == "mattergen" else "diffcsp")))
    resource_path(config["environment_file"])
    directory = resource_path(config["model_dir"])
    model = directory.name
    for filename in MODEL_FILES[model]:
        resource_path(str(directory / filename))
    if kind == "mattergen":
        resource_path(str(directory / "checkpoints/last.ckpt"))
    else:
        for path in directory.glob("*.ckpt"):
            resource_path(str(path))


def inspect_model(kind: str, model: str, directory: Path) -> dict:
    """Inspect one known folder without importing a generator or deserializing a checkpoint."""
    mode = MODELS[kind][model][0]
    row = {"model_id": model, "mode": mode}
    try:
        resource_path(str(directory))
        if not directory.exists():
            return {**row, "status": "missing", "reason": model}
        if not directory.is_dir() or directory.name != model:
            raise ValueError("Expected a directory named " + model)
        if kind == "mattergen":
            checkpoint = directory / "checkpoints/last.ckpt"
        else:
            matches = list(directory.glob("*.ckpt"))
            if not matches:
                return {**row, "status": "missing", "reason": "*.ckpt"}
            if len(matches) != 1:
                raise ValueError("CrystalFlow requires exactly one checkpoint")
            checkpoint = matches[0]
        hashes, signatures = {}, {}
        for path in [*(directory / name for name in MODEL_FILES[model]), checkpoint]:
            relative = str(path.relative_to(directory))
            resource_path(str(path))
            if not path.exists():
                return {**row, "status": "missing", "reason": relative}
            signature = _signature(path)
            signatures[relative] = signature
            hashes[str(path)] = _catalog_digest(path, signature)
        verify_model_files({"model_id": model, "model_dir": directory}, hashes)
        return {**row, "status": "ready", "signatures": signatures}
    except (OSError, ValueError) as error:
        return {**row, "status": "invalid", "reason": str(error)}


def model_folder(entry: dict, model: str) -> Path:
    """Resolve a frozen per-model binding or the original shared root."""
    directory = entry.get("model_dirs", {}).get(model)
    if directory:
        return Path(directory).expanduser()
    return Path(entry["paths"]["model_root"]).expanduser() / model


def first_complete_model(kind: str, model: str, directories: list[Path]) -> dict:
    """Try whole model directories in priority order and retain the most informative failure."""
    failures = []
    for directory in dict.fromkeys(directories):
        row = inspect_model(kind, model, directory)
        row["model_dir"] = str(directory)
        if row["status"] == "ready":
            return row
        failures.append(row)
    return max(failures, key=lambda r: (r["status"] == "invalid", r["reason"] != model))


def discover_models(entry: dict, *, refresh=False, only=None) -> list[dict]:
    """Check pinned locations. When refreshing a catalog, also find newly installed models."""
    kind = entry["kind"]
    paths = entry["paths"]
    source = Path(paths["source_root"]).expanduser()
    rows = []
    for model in MODELS[kind]:
        if only and model != only:
            continue
        candidates = [model_folder(entry, model)]
        if refresh:
            candidates.extend(
                [
                    Path(paths["model_root"]).expanduser() / model,
                    source / OFFICIAL_FOLDERS[kind] / model,
                    source / "model" / model,
                ]
            )
        rows.append(first_complete_model(kind, model, candidates))
    return rows
