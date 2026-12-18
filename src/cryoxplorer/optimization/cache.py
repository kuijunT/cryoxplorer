"""Private, content-addressed, non-executable model snapshots for Symmetrix."""

from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import stat
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import lru_cache
from importlib import metadata, util
from pathlib import Path

from cryoxplorer.paths import contains_symlink
from cryoxplorer.store.common import atomic_bytes, canonical, digest, write_json


def private_dir(path: Path) -> Path:
    """Require a real 0700 directory belonging to the current Linux account."""
    path = path.expanduser().absolute()
    if ".." in path.parts or contains_symlink(path):
        raise PermissionError("Unsafe cache directory")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700 or not stat.S_ISDIR(info.st_mode):
        raise PermissionError("Cache directory must be private and owned by this user")
    return path


def cache_root() -> Path:
    """Return the user-owned data cache. Executable JIT files stay node-local."""
    home = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return private_dir(Path(os.environ.get("CRYOX_CACHE_DIR") or home / "cryoxplorer"))


def regular(path: Path) -> None:
    """Reject cache files from another user, public files and link aliases."""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("Unsafe cache file")


@contextmanager
def publish_lock(path: Path) -> Iterator[None]:
    """Serialize builders under a private parent. Closing the handle releases a crashed builder's lock."""
    flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError("Unsafe cache lock")
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


@lru_cache(maxsize=1)
def versions() -> dict:
    """Include source digests because local package builds can share a version."""
    packages = {}
    for package in ("airsspy", "symmetrix-xl", "mace-torch", "torch", "numpy", "ase"):
        try:
            packages[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            packages[package] = "missing"
    for name, filename in (("airsspy", "jf/ml_runners.py"), ("symmetrix", "extract_mace_data.py")):
        spec = util.find_spec(name)
        if spec and spec.origin:
            target = Path(spec.origin).parent / filename
            if target.is_file():
                packages[filename] = digest(target)
    return packages


def fingerprint(data: object) -> str:
    """Hash a canonical JSON identity."""
    return hashlib.sha256(canonical(data).encode()).hexdigest()


def _validate(blob: bytes, species: list[int]) -> None:
    data = json.loads(blob)
    if not isinstance(data, dict) or data.get("atomic_numbers") != species or not species:
        raise ValueError("Converted model has a different element mapping")
    if data.get("num_elements") != len(species) or not math.isfinite(data.get("r_cut", math.nan)) or data["r_cut"] <= 0:
        raise ValueError("Invalid Symmetrix model metadata")
    # Reject nonfinite model weights before publishing a reusable snapshot.
    json.dumps(data, allow_nan=False, separators=(",", ":"))


def model_snapshot(identity: dict, work: Path, convert: Callable[[Path], Path]) -> tuple[Path, str, str]:
    """Publish once under a per-key lock. Untrusted shared data never reaches the calculator."""
    key = fingerprint(identity)
    local = private_dir(work / ".converted")

    def isolated(reason):
        # Do not reuse pre-existing bytes after any integrity failure.
        folder = Path(tempfile.mkdtemp(dir=local))
        return convert(folder), "private", reason

    try:
        folder = private_dir(private_dir(cache_root() / "models") / key)
        lock = folder / "publish.lock"
    except OSError:
        return isolated("unavailable")
    target, manifest = folder / "model.json", folder / "manifest.json"
    # Never mask errors raised by the actual converter.
    converting = False
    try:
        with publish_lock(lock):
            if target.exists() or manifest.exists() or target.is_symlink() or manifest.is_symlink():
                regular(manifest)
                regular(target)
                if json.loads(manifest.read_bytes()) != {"identity": identity, "sha256": digest(target)}:
                    raise ValueError("Converted model checksum mismatch")
                return target, "hit", "verified"
            with tempfile.TemporaryDirectory(dir=local) as tmp:
                converting = True
                original = convert(Path(tmp))
                converting = False
                if original.parent != Path(tmp) or original.is_symlink():
                    raise ValueError("Unexpected converter output")
                blob = original.read_bytes()
                _validate(blob, identity["species"])
                atomic_bytes(target, blob)
                write_json(manifest, {"identity": identity, "sha256": hashlib.sha256(blob).hexdigest()})
            return target, "built", "new_key"
    except (OSError, ValueError, TypeError, KeyError):
        if converting:
            raise
        return isolated("invalid_or_unwritable")
