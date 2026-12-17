"""CryoXplorer crystal structure exploration toolkit."""

import tomllib
from importlib.metadata import version
from pathlib import Path

_source = Path(__file__).resolve().parents[1]
if _source.name == "src" and (_source.parent / "pyproject.toml").is_file():
    # Editable installs can retain stale distribution metadata after a version change.
    __version__ = tomllib.loads((_source.parent / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
else:
    __version__ = version("cryoxplorer")
