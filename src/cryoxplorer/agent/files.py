"""Bounded, read-only access to one verified experiment's scientific files."""

import base64
import hashlib
import heapq
import os
import re
import stat
import tempfile
from pathlib import Path

from cryoxplorer.agent.artifacts import _geometry
from cryoxplorer.agent.storage import PAGE_SIZE, directory_fd

CHUNK_BYTES = 1024 * 1024
PREVIEW_BYTES = 128 * 1024
STRUCTURE_BYTES = 8 * 1024 * 1024
_STRUCTURES = {".cell", ".res", ".cif"}
_TEXT = _STRUCTURES | {".csv", ".json", ".jsonl", ".log", ".txt", ".xyz", ".extxyz", ".yaml", ".yml", ".sbatch"}
_DOWNLOAD = _TEXT | {".traj"}


def _parts(value: str) -> tuple[str, ...]:
    if not isinstance(value, str) or len(value) > 4096:
        raise ValueError("Invalid file path")
    parts = tuple(value.split("/")) if value else ()
    if any(not p or p.startswith(".") or "\\" in p or not p.isprintable() for p in parts):
        raise ValueError("Use a relative experiment path without hidden files or traversal")
    return parts


def _permitted(section: str, parts: tuple[str, ...], entry: dict, systems: set[str]) -> bool:
    """Limit shared historical output trees to this run's tasks, backend and run ID."""
    if not parts:
        return True
    first = parts[0]
    if section == "management":
        return first == "resources" or (len(parts) == 1 and first in {"events.jsonl", "manager.log"})
    if section == "run":
        return (
            first in systems
            or first in {"inputs", "submissions"}
            or len(parts) == 1
            and (
                first in {"run.json", "worker.sbatch", "local-execution.json"}
                or bool(re.fullmatch(r"slurm-\d+_\d+\.log", first))
            )
        )
    if entry["task_run"]:
        if first != "tasks":
            return False
        parts = parts[1:]
        if not parts:
            return True
    if parts[0] not in systems:
        return False
    if len(parts) == 1:
        return True
    if entry.get("output_layout") == "composition" and parts[1] != "relax":
        if len(parts) == 2 and parts[1] == f"{parts[0]}.cell":
            return True
        if not re.fullmatch(r"[A-Z][A-Za-z0-9()]*|unclassified", parts[1]):
            return False
        if len(parts) == 2:
            return True
        parts = parts[1:]
        if parts[1] not in {"generation", "relax"}:
            return False
    if parts[1] == "relax":
        return (len(parts) < 3 or parts[2] == entry["backend"]) and (len(parts) < 4 or parts[3] == entry["run_id"])
    return parts[1] in {"generation", "candidates", f"{parts[0]}.cell"}


def _version(info: os.stat_result) -> str:
    identity = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    return hashlib.sha256(str(identity).encode("ascii")).hexdigest()


def _structure(name: str) -> bool:
    return Path(name).suffix.lower() in _STRUCTURES and name.lower() != "packed.res"


def _regular(info: os.stat_result) -> bool:
    # Reject hard links as well as symlinks, pipes, sockets and device files.
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1


def _visible(item: os.DirEntry, section, parts, entry, systems):
    name = item.name
    if not name.isprintable() or name.startswith(".") or "\\" in name:
        return False
    if not _permitted(section, (*parts, name), entry, systems):
        return False
    if item.is_dir(follow_symlinks=False):
        return True
    return os.path.splitext(name)[1].lower() in _DOWNLOAD and item.is_file(follow_symlinks=False)


def _list(path, section, parts, entry, systems, after):
    """Keep only one page of names in memory. Stat sizes and timestamps on demand."""
    if not isinstance(after, str) or len(after) > 255:
        raise ValueError("Invalid file cursor")
    result = []
    with directory_fd(path, read=True) as fd:
        with os.scandir(fd) as children:
            names = heapq.nsmallest(
                PAGE_SIZE + 1,
                (c.name for c in children if c.name > after and _visible(c, section, parts, entry, systems)),
            )
        for name in names[:PAGE_SIZE]:
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            folder = stat.S_ISDIR(info.st_mode)
            if not folder and not _regular(info):
                continue
            result.append(
                {
                    "name": name,
                    "directory": folder,
                    "modified": info.st_mtime,
                    "size": None if folder else info.st_size,
                    "preview": not folder and Path(name).suffix.lower() in _TEXT,
                    "structure": not folder and _structure(name) and info.st_size <= STRUCTURE_BYTES,
                }
            )
    return {"path": str(path), "items": result, "next": names[PAGE_SIZE - 1] if len(names) > PAGE_SIZE else None}


def _read(path: Path, op: str, data: dict):
    """Check the opened inode before and after each bounded read, even for an active log."""
    suffix = path.suffix.lower()
    if suffix not in _DOWNLOAD or (op == "file_preview" and suffix not in _TEXT):
        raise ValueError("Unsupported file type")
    offset = data.get("offset", 0)
    if type(offset) is not int or offset < 0 or (offset and (op != "file_read" or not data.get("version"))):
        raise ValueError("Invalid file offset or version")
    with directory_fd(path.parent) as parent:
        if not _regular(os.stat(path.name, dir_fd=parent, follow_symlinks=False)):
            raise ValueError("Expected a single regular file")
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        try:
            info = os.fstat(fd)
            version = _version(info)
            if not _regular(info) or data.get("version", version) != version:
                raise ValueError("File changed. Refresh the listing and retry.")
            if offset > info.st_size:
                raise ValueError("Invalid file offset")
            limit = CHUNK_BYTES
            if op == "file_preview":
                limit = PREVIEW_BYTES
            elif op == "file_structure":
                if not _structure(path.name) or not 0 < info.st_size <= STRUCTURE_BYTES:
                    raise ValueError("Select a single CELL, RES or CIF structure up to 8 MiB")
                limit = STRUCTURE_BYTES
            content = os.pread(fd, limit, offset)
            if _version(os.fstat(fd)) != version or len(content) != min(limit, info.st_size - offset):
                raise ValueError("File changed while reading. Try again.")
        finally:
            os.close(fd)
    if op == "file_preview":
        return {"text": content.decode("utf-8", errors="replace"), "truncated": info.st_size > len(content)}
    if op == "file_structure":
        from cryoxplorer.evaluation.matching import load_structure

        # Parse exactly the bytes read through O_NOFOLLOW, never reopen the selected path.
        with tempfile.NamedTemporaryFile(suffix=suffix) as snapshot:
            snapshot.write(content)
            snapshot.flush()
            structure = load_structure(Path(snapshot.name))
            if not 0 < len(structure) <= 20000:
                raise ValueError("Select a structure with 1 to 20000 sites")
            return _geometry(structure)
    return {"size": info.st_size, "version": version, "data": base64.b64encode(content).decode("ascii")}


def access(control: Path, entry: dict, root: Path, run: dict, op: str, data: dict):
    """Resolve sections from the validated registration, never from caller-supplied roots."""
    sections = {"run": root, "outputs": Path(run["spec"]["output_dir"]), "management": control}
    section = data.get("section")
    if op == "files" and section is None:
        resources = control / "resources"
        return {
            "experiment_dir": entry.get("experiment_dir"),
            "run_dir": str(root),
            "output_dir": str(sections["outputs"]),
            "management_dir": str(control),
            "resource_dir": str(resources) if not resources.is_symlink() and resources.is_dir() else None,
        }
    if section not in sections:
        raise ValueError("Unknown experiment file section")
    entry = {**entry, "output_layout": run["spec"].get("output_layout")}
    parts = _parts(data.get("path", ""))
    systems = set(entry["systems"])
    if not _permitted(section, parts, entry, systems):
        raise PermissionError("File is outside the selected experiment")
    path = sections[section].joinpath(*parts)
    if op == "files":
        if not parts and section == "outputs" and not path.exists():
            return {"path": str(path), "items": [], "next": None}
        return _list(path, section, parts, entry, systems, data.get("after", ""))
    if not parts:
        raise ValueError("Select a file")
    return _read(path, op, data)
