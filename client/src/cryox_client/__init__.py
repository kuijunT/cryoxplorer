"""CryoXplorer client. No imports from the Linux scientific environment."""

import tomllib
from importlib.metadata import version
from pathlib import Path

PROTOCOL = 1
_source = Path(__file__).resolve().parents[1]
if _source.name == "src" and (_source.parent / "pyproject.toml").is_file():
    __version__ = tomllib.loads((_source.parent / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
else:
    __version__ = version("cryox-client")
