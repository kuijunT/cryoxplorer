"""Download the reviewed Windows desktop files without executing any dependency's build scripts."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

LOCK = Path(__file__).resolve().parents[1] / "client/locks/windows-desktop-cp314-amd64.txt"


def _download(url: str, domain: str) -> bytes:
    """Read a bounded HTTPS resource from the package registry."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != domain:
        raise ValueError("Unexpected package URL")
    curl = shutil.which("curl")
    if curl is None:
        raise FileNotFoundError("Use a build host with curl, or supply the locked packages offline.")
    data = subprocess.check_output(
        [
            curl,
            "--disable",
            "--fail",
            "--silent",
            "--show-error",
            "--proto",
            "=https",
            "--max-time",
            "45",
            "--max-filesize",
            str(4 * 1024 * 1024),
            "--retry",
            "2",
            "--",
            url,
        ],
        timeout=150,
    )
    if len(data) > 4 * 1024 * 1024:
        raise ValueError("Unexpected package size")
    return data


def fetch(destination: Path):
    """Cache the exact wheels and single source archive pinned in the desktop lock."""
    destination.mkdir(parents=True, exist_ok=True)
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        requirement, checksum = line.split(" --hash=sha256:")
        name, version = requirement.split("==")
        info = json.loads(_download(f"https://pypi.org/pypi/{name}/{version}/json", "pypi.org"))
        files = [item for item in info["urls"] if item["digests"]["sha256"] == checksum and not item["yanked"]]
        if len(files) != 1:
            raise ValueError(f"Unavailable or withdrawn package: {requirement}")
        item = files[0]
        filename = item["filename"]
        if "/" in filename or "\\" in filename or ":" in filename or not filename.endswith((".whl", ".tar.gz")):
            raise ValueError("Invalid package name")
        target = destination / filename
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == checksum:
            continue
        content = _download(item["url"], "files.pythonhosted.org")
        if hashlib.sha256(content).hexdigest() != checksum:
            raise ValueError(f"Wrong SHA-256 digest for {filename}")
        with tempfile.TemporaryDirectory(dir=destination) as work:
            staged = Path(work) / filename
            staged.write_bytes(content)
            staged.replace(target)
        print(filename)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    fetch(parser.parse_args().destination)
