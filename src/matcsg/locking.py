"""Small advisory-lock helper shared by local and Slurm workflows."""

from __future__ import annotations

import fcntl
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def lock_is_held(path: Path, *, shared: bool = False) -> bool:
    """Inspect an existing advisory lock without creating a file."""
    try:
        with path.open("r", encoding="utf-8") as handle:
            try:
                fcntl.flock(handle.fileno(), (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except FileNotFoundError:
        pass
    return False


@contextmanager
def file_lock(path: Path, blocking: bool = True, *, shared: bool = False) -> Iterator[None]:
    """Hold an advisory lock while preserving the lock file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # NFS implements shared flock as a read lock, requiring a readable descriptor.
    with path.open("a+" if shared else "a", encoding="utf-8") as handle:
        operation = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
        if not blocking:
            operation |= fcntl.LOCK_NB
        try:
            fcntl.flock(handle.fileno(), operation)
        except BlockingIOError as error:
            raise RuntimeError(f"任务锁正在被其他进程持有：{path}") from error
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
