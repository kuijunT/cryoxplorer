"""Filesystem path safety helpers shared by manifests, workspaces and reports."""

from __future__ import annotations

from pathlib import Path


def contains_symlink(*paths: str | Path) -> bool:
    """Return whether any given path or one of its ancestors is a symbolic link."""
    for raw in paths:
        path = Path(raw)
        if any(candidate.is_symlink() for candidate in (path, *path.parents)):
            return True
    return False
