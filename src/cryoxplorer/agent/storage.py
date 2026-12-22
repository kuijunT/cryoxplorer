"""User-authorized Linux storage roots and durable experiment locations."""

import hashlib
import heapq
import json
import os
import re
import shutil
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from cryoxplorer.agent.resources import Resources, check_files, confined, identifier
from cryoxplorer.locking import file_lock
from cryoxplorer.store import write_json

PAGE_SIZE = 100


@contextmanager
def directory_fd(path: Path, *, read: bool = False) -> Iterator[int]:
    """Pin every parent without following symlinks, including during directory replacement."""
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Expected an absolute directory without traversal")
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_PATH
    fd = os.open("/", flags)
    try:
        for index, part in enumerate(path.parts[1:], 2):
            mode = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW if read and index == len(path.parts) else flags
            child = os.open(part, mode, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _private(path: Path) -> os.stat_result:
    """Check ownership on every connection. Site admins may revoke access while connected."""
    info = path.stat(follow_symlinks=False)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise PermissionError(f"Use a directory you own without group/other write access: {path}")
    return info


def _identity(info: os.stat_result) -> list[int]:
    """Identify a shared NFS directory across hosts with different kernel device numbers."""
    device = info.st_dev
    if os.major(device) == 0:
        # NFS can report f_fsid=0. Its export name stays stable across per-host mount IDs.
        number = f"0:{os.minor(device)}".encode("ascii")
        try:
            mounts = Path("/proc/self/mountinfo").read_bytes().splitlines()
        except OSError:
            mounts = []
        for mount in mounts:
            fields = mount.split(b" ", 3)
            if len(fields) < 4 or fields[2] != number:
                continue
            kind, source, *_ = fields[3].split(b" - ", 1)[1].split()
            if kind in {b"nfs", b"nfs4"}:
                # Negative keys cannot collide with a local st_dev.
                device = -1 - int.from_bytes(hashlib.sha256(source).digest()[:16], "big")
            break
    return [device, info.st_ino]


def directory_identity(path: Path) -> list[int]:
    """Bind a previously selected mount and directory, including writable project subfolders."""
    return _identity(_private(path))


def _workspace(resources: Resources) -> Path:
    path = resources.workspace
    confined(path, (path,))
    if path.exists():
        _private(path)
    return path


def prepare_index(resources: Resources) -> Path:
    """Create the local registry only for an explicit write, never during a preview."""
    workspace = _workspace(resources)
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
    _private(workspace)
    index = confined(workspace / ".cryoxplorer", (workspace,))
    index.mkdir(mode=0o700, exist_ok=True)
    _private(index)
    return index


def _roots(resources: Resources) -> dict[str, list[int]]:
    filename = _workspace(resources) / ".cryoxplorer" / "storage.json"
    check_files(filename)
    if not filename.exists():
        return {}
    info = filename.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise PermissionError("Unsafe storage registry permissions")
    saved = json.loads(filename.read_text(encoding="utf-8"))
    if not isinstance(saved, dict) or not all(
        isinstance(v, list) and len(v) == 2 and all(type(i) is int for i in v) for v in saved.values()
    ):
        raise ValueError("Invalid storage registry")
    return saved


def _allowed_name(name: str) -> bool:
    # Slurm expands percent escapes in --output even when argv is passed directly.
    return (
        isinstance(name, str)
        and bool(name)
        and name == name.strip()
        and name.isprintable()
        and not name.startswith(".")
        and name not in {"runs", "outputs"}
        and not any(char in name for char in "/\\%")
        and len(os.fsencode(name)) <= 255
    )


def _parse(value: str) -> Path:
    if not isinstance(value, str) or not value or value.strip() != value or not value.isprintable():
        raise ValueError("Enter a directory path without control characters")
    if value.startswith("~") and not value.startswith("~/"):
        raise ValueError("Use ~/ for your own home directory")
    path = Path(value).expanduser()
    if ".." in path.parts or "\\" in value or "%" in value or value.startswith("//"):
        raise ValueError("Invalid storage path")
    return path


def _reserved(path: Path) -> bool:
    return (path / ".cryoxplorer").exists() or (path / "run.json").exists() or (path / ".workflow").exists()


def _new_root(resources: Resources, path: Path) -> list[int]:
    """Only an existing personal data directory can extend the writable namespace."""
    confined(path, (path,))
    if (
        path == Path("/")
        or Path.home().is_relative_to(path)
        or path.parts[1] in {"dev", "proc", "sys"}
        or any(part.startswith(".") for part in path.parts[1:])
        or any(path.is_relative_to(p) or p.is_relative_to(path) for p in (resources.workspace, *resources.history))
        or any(_reserved(p) for p in (path, *path.parents))
    ):
        raise ValueError("Choose a dedicated data folder outside reserved and history directories")
    return directory_identity(path)


def _authorize(resources: Resources, path: Path, confirmed: bool):
    if confirmed is not True:
        raise ValueError("Confirm the storage directory first")
    _new_root(resources, path)
    _describe(path)
    index = prepare_index(resources)
    lock = index / "storage.lock"
    check_files(lock)
    with file_lock(lock):
        saved = _roots(resources)
        identity = _new_root(resources, path)
        for item, previous in saved.items():
            if path == Path(item):
                if identity != previous:
                    raise ValueError("Storage directory changed. Check the mount.")
                return
            if path.is_relative_to(item) or Path(item).is_relative_to(path):
                raise ValueError("Use a separate data directory or browse an existing location")
        saved[str(path)] = identity
        write_json(index / "storage.json", saved)


def _require_root(resources: Resources, path: Path) -> Path:
    """Reject missing or replaced drives without recreating them on the underlying filesystem."""
    workspace = _workspace(resources)
    if path.is_relative_to(workspace):
        return workspace
    for raw, identity in _roots(resources).items():
        root = Path(raw)
        if path.is_relative_to(root):
            if _new_root(resources, root) != identity:
                raise ValueError(f"Storage directory changed. Check the mount: {root}")
            return root
    raise PermissionError("Choose the default workspace or authorize this data directory in Environments")


def parent_directory(resources: Resources, value: str) -> Path:
    """Resolve a user-supplied parent, never an arbitrary run or output path."""
    path = resources.workspace if value == "" else resources.workspace / _parse(value)
    root = _require_root(resources, path)
    confined(path, (root,))
    folder = root
    for part in path.relative_to(root).parts:
        folder /= part
        if not _allowed_name(part) or _reserved(folder) or folder in resources.history:
            raise ValueError("Choose a project folder outside managed runs and history")
        _private(folder)
    return path


def _describe(path: Path) -> dict:
    """Use the nearest existing directory for a yet-to-be-created default workspace."""
    existing = path
    while not existing.exists() and existing != existing.parent:
        existing = existing.parent
    if not existing.is_dir() or not os.access(existing, os.R_OK | os.W_OK | os.X_OK):
        raise PermissionError(f"Directory is not readable and writable: {existing}")
    free = shutil.disk_usage(existing).free
    if free <= 0:
        raise OSError(f"No free space on {existing}")
    return {"path": str(path), "writable": True, "free_bytes": free, "exists": path == existing}


def experiment_name(name: str, uid: str) -> str:
    """Map the original display name to its exact filesystem component."""
    if not isinstance(name, str) or not name.strip() or not name.isprintable() or len(name) > 150:
        raise ValueError("Enter an experiment name of at most 150 characters")
    safe = re.sub(r'[/\\%:*?"<>|]', "_", name).strip(" .")
    safe = safe.encode("utf-8")[:230].decode("utf-8", errors="ignore").rstrip() or "experiment"
    return f"{safe}-{identifier(uid)[:8]}"


def experiment_directory(parent: Path, name: str, uid: str) -> Path:
    """Preserve the display name separately and fit the directory in a Linux filename."""
    path = parent / experiment_name(name, uid)
    if path.is_symlink() or path.exists():
        raise FileExistsError(f"Experiment directory already exists: {path}")
    return path


def destination(resources: Resources, value: str, name: str, uid: str) -> Path:
    """Validate a proposed experiment location without creating any files."""
    parent = parent_directory(resources, value)
    _describe(parent)
    return experiment_directory(parent, name, uid)


def resolve_control(resources: Resources, uid: str) -> Path:
    """Read a compact location pointer, falling back only for pre-location registrations."""
    registry = resources.registration(uid)
    pointer = registry / "location.json"
    check_files(pointer)
    if not pointer.exists():
        return registry
    location = json.loads(pointer.read_text(encoding="utf-8"))
    base = Path(location["directory"])
    if location["id"] != uid or not base.name.endswith("-" + uid[:8]) or (registry / "entry.json").exists():
        raise ValueError("Conflicting experiment location")
    parent_directory(resources, str(base.parent))
    confined(base, (base.parent,))
    if directory_identity(base) != location["identity"]:
        raise ValueError("Experiment directory has changed")
    return confined(base / ".cryoxplorer" / uid, (base,))


def reserve(resources: Resources, uid: str, checked: dict, registration: str) -> Path:
    """Claim a fresh experiment exclusively under the per-ID registration lock."""
    path = Path(checked["experiment_dir"])
    parent = parent_directory(resources, str(path.parent))
    pointer = resources.registration(uid) / "location.json"
    check_files(pointer)
    with directory_fd(parent) as fd:
        info = os.fstat(fd)
        if "parent_identity" in checked and checked["parent_identity"] != _identity(info):
            raise ValueError("Storage directory changed. Check the mount and validate again.")
        os.mkdir(path.name, mode=0o700, dir_fd=fd)
        created = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
        location = {
            "id": uid,
            "directory": str(path),
            "identity": _identity(created),
            "registration": registration,
            "config_hash": checked["config_hash"],
            "attempts": checked["attempts"],
        }
        try:
            write_json(pointer, location)
        except OSError as error:
            # The index can fill up independently of the data drive. Release only our empty directory.
            try:
                current = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
                if not pointer.exists() and os.path.samestat(created, current):
                    os.rmdir(path.name, dir_fd=fd)
            except OSError as cleanup:
                error.add_note(f"Could not release the unused reservation at {path}: {cleanup}")
            raise
    control = confined(path / ".cryoxplorer" / uid, (parent,))
    if directory_identity(path) != location["identity"]:
        raise ValueError("Experiment directory has changed")
    control.mkdir(mode=0o700, parents=True)
    return control


def _project(item: os.DirEntry, path: Path, history: tuple[Path, ...]) -> bool:
    """Skip inaccessible children without failing the rest of a directory listing."""
    child = path / item.name
    if not _allowed_name(item.name) or child in history or not item.is_dir(follow_symlinks=False):
        return False
    try:
        _private(child)
        return not _reserved(child) and os.access(child, os.R_OK | os.W_OK | os.X_OK)
    except (FileNotFoundError, PermissionError):
        return False


def _folders(path: Path, after: str, history: tuple[Path, ...]) -> dict:
    if not isinstance(after, str):
        raise ValueError("Invalid folder cursor")
    folders = []
    if path.exists():
        with directory_fd(path, read=True) as fd, os.scandir(fd) as entries:
            folders = heapq.nsmallest(
                PAGE_SIZE + 1,
                (item.name for item in entries if item.name > after and _project(item, path, history)),
            )
    return {"items": folders[:PAGE_SIZE], "next": folders[PAGE_SIZE - 1] if len(folders) > PAGE_SIZE else None}


def handle(resources: Resources, op: str, data: dict):
    """Dispatch environment-scoped directory operations without exposing file contents."""
    value = data.get("path", "")
    if op in {"storage_roots", "storage_authorize"}:
        if op == "storage_authorize":
            _authorize(resources, _parse(value), data.get("confirmed", False))
        result = []
        for raw in (str(resources.workspace), *_roots(resources)):
            try:
                info = _describe(parent_directory(resources, raw))
            except (OSError, ValueError) as exc:
                info = {"path": raw, "writable": False, "error": str(exc)}
            result.append(info)
        return result
    if op == "storage_check" and data.get("new_root") is True:
        path = _parse(value)
        _new_root(resources, path)
        return _describe(path)
    path = parent_directory(resources, value)
    info = _describe(path)
    if op == "storage_check":
        if data.get("name"):
            info["experiment_dir"] = str(experiment_directory(path, data["name"], data["id"]))
        return info
    if op == "storage_mkdir":
        name = data["name"]
        if not _allowed_name(name) or path / name in resources.history:
            raise ValueError("Enter one non-reserved folder name")
        if path == resources.workspace:
            prepare_index(resources)
        with directory_fd(path) as fd:
            os.mkdir(name, mode=0o700, dir_fd=fd)
        return _describe(path / name)
    if op == "storage_browse":
        root = _require_root(resources, path)
        return {**info, "root": str(root), **_folders(path, data.get("after", ""), resources.history)}
    raise ValueError("Unknown storage operation")
