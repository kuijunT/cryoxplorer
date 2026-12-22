"""Synchronize release metadata and user-facing versions from the root pyproject.toml."""

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NUMBER = r"(?:0|[1-9][0-9]*)"
VERSION = rf"{NUMBER}\.{NUMBER}\.{NUMBER}"
DOCUMENT_VERSION = re.compile(
    rf"(MATCSG[ -]|matcsg(?:[_-](?:client|generators))?(?:-|==)){VERSION}(?:\+workbench\.\d+)?(?![0-9+])"
)


def _metadata(path: Path, text: str, version: str) -> str:
    """Edit only project versions, preserving dependency pins and formatting."""
    if path.suffix == ".toml":
        project = tomllib.loads(text)["project"]
        previous = project["version"]
        updated = text.replace(f'version = "{previous}"', f'version = "{version}"', 1)
        if tomllib.loads(updated)["project"]["version"] != version:
            raise ValueError(f"Expected a static project version in {path}")
        return updated

    data = json.loads(text)
    lock = path.name == "package-lock.json"
    data["version"] = version
    if lock:
        data["packages"][""]["version"] = version
    updated = re.sub(r'("version":\s*)"[^"]+"', rf'\g<1>"{version}"', text, count=2 if lock else 1)
    if json.loads(updated) != data:
        raise ValueError(f"Unexpected npm metadata layout in {path}")
    return updated


def synchronize(root: Path, *, write: bool) -> list[Path]:
    """Return stale paths relative to root. Only --write updates those files."""
    version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if not re.fullmatch(VERSION, version):
        raise ValueError("Use a numeric MAJOR.MINOR.PATCH release version")
    changes = {}
    for name in (
        "client/pyproject.toml",
        "external/generators/pyproject.toml",
        "frontend/package.json",
        "frontend/package-lock.json",
    ):
        path = root / name
        text = path.read_text(encoding="utf-8")
        updated = _metadata(path, text, version)
        if updated != text:
            changes[path] = updated

    # Only current guides are synchronized. Historical evidence and third-party releases stay fixed.
    for pattern in (
        "CHANGELOG.md",
        "README*.md",
        "docs/*.md",
        "docs/cli-parameters.html",
        "docs/maintenance/workbench*.md",
        "desktop/README*",
    ):
        for path in root.glob(pattern):
            text = path.read_text(encoding="utf-8")
            updated = DOCUMENT_VERSION.sub(rf"\g<1>{version}", text)
            if updated != text:
                changes[path] = updated
    if write:
        for path, text in changes.items():
            path.write_text(text, encoding="utf-8")
    return [path.relative_to(root) for path in changes]


def main() -> int:
    """Fail checking when a release component or guide has drifted."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args()
    changed = synchronize(ROOT, write=args.write)
    for path in changed:
        print(path)
    if changed and args.check:
        print("Run python scripts/sync_version.py --write to synchronize the release.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
