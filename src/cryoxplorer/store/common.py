"""Deterministic serialization and atomic file helpers for immutable run state."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def now() -> str:
    return datetime.now(UTC).isoformat()


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as handle:
        for data in iter(lambda: handle.read(1024 * 1024), b""):
            result.update(data)
    return result.hexdigest()


def component(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.()-]*", value):
        raise ValueError(f"Unsafe path component: {value!r}")
    return value


def atomic_bytes(path: Path, data: bytes, *, exclusive: bool = False) -> None:
    """Publish complete bytes. Exclusive publication also rejects stale negative NFS lookups."""
    atomic_chunks(path, (data,), exclusive=exclusive)


def atomic_chunks(path: Path, chunks: Iterable[bytes], *, exclusive: bool = False) -> None:
    """Stream a potentially large aggregate into one durable, atomically published file."""
    _publish_chunks(path, chunks, exclusive=exclusive, durable=True)


def write_live_json(path: Path, value: Any) -> None:
    """Publish a replaceable progress snapshot without blocking on a disk flush.

    A crash can lose the latest snapshot. Always use write_json for scientific
    files, control records, per-worker results and terminal states.
    """
    _publish_chunks(path, ((canonical(value) + "\n").encode(),), exclusive=False, durable=False)


def _publish_chunks(path: Path, chunks: Iterable[bytes], *, exclusive: bool, durable: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".commit-", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            for chunk in chunks:
                handle.write(chunk)
            handle.flush()
            if durable:
                os.fsync(handle.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        if exclusive:
            os.link(temporary, path, follow_symlinks=False)
        else:
            temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path: Path, value: Any, *, exclusive: bool = False) -> None:
    atomic_bytes(path, (canonical(value) + "\n").encode(), exclusive=exclusive)
