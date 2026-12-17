"""Exercise a native, extracted client across installation, replacement and rollback."""

import argparse
import json
import os
import re
import signal
import subprocess
import tempfile
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from threading import Timer


def _command(folder: Path) -> list[str]:
    if os.name == "nt":
        runtime = folder / "_runtime" if (folder / "CryoXplorer.exe").is_file() else folder
        return [str(runtime / "python.exe"), "-m", "cryox_client.launcher"]
    return [str(folder / "CryoXplorer")]


@contextmanager
def _start(folder: Path, root: Path):
    """Read the launcher's private URL in memory only, using an empty per-test data directory."""
    env = {k: v for k, v in os.environ.items() if k not in {"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"}}
    with subprocess.Popen(
        [*_command(folder.resolve()), "--no-browser", "--data-dir", str(root)],
        cwd=root.parent,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
    ) as child:
        timer = Timer(90, child.kill)
        timer.start()
        try:
            if child.stdout is None:
                raise RuntimeError("Missing launcher pipe")
            for line in child.stdout:
                match = re.search(rb"http://127\.0\.0\.1:(\d+)/#session=([A-Za-z0-9_-]+)", line)
                if match:
                    break
            else:
                raise RuntimeError("Launcher exited before startup")
            origin = f"http://127.0.0.1:{int(match[1])}"
            token = match[2].decode()

            def query(path, data=None):
                conn = HTTPConnection("127.0.0.1", int(match[1]), timeout=25)
                try:
                    headers = {
                        "Content-Type": "application/json",
                        "X-Cryox-Session": token,
                        "X-Cryox-CSRF": "1",
                        "Origin": origin,
                    }
                    conn.request(
                        "GET" if data is None else "POST",
                        "/api/v1/" + path,
                        None if data is None else json.dumps(data),
                        headers,
                    )
                    response = conn.getresponse()
                    if response.status != 200:
                        raise RuntimeError(f"Unexpected response for {path}: {response.status}")
                    return json.loads(response.read())
                finally:
                    conn.close()

            yield query
        finally:
            timer.cancel()
            if child.poll() is None:
                if os.name == "nt":
                    child.terminate()
                else:
                    child.send_signal(signal.SIGINT)
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                    raise


def verify(folder: Path, previous: Path | None = None):
    """Boot clean, save a template and preference, and check both directions of client replacement."""
    executable = folder.resolve() / "CryoXplorer.exe"
    if os.name == "nt" and executable.is_file():
        # Launch from a different working directory to test the relocatable GUI entry.
        with tempfile.TemporaryDirectory(prefix="cryox-desktop-") as cwd:
            subprocess.run([str(executable), "--self-test"], cwd=cwd, check=True, timeout=100)
        print("Windows GUI opened the demo dashboard and shut down successfully.")
    settings = {"environment": "demo", "language": "en"}
    example = {"name": "回归 Si", "formulas": ["Si"], "options": {"num_structures": 3}, "relaxation": {}}
    template = {"name": "trial", "value": example}
    with tempfile.TemporaryDirectory(prefix="cryox-install-") as tmp:
        root = Path(tmp) / "用户 data"
        prior = previous or folder
        with _start(prior, root) as query:
            if query("experiments") or query("environments")["templates"]:
                raise RuntimeError("Unexpected data on initial startup")
            query("preferences", settings)
            query("templates", template)
            query("environments/demo/check", {})
            ids = [e["id"] for e in query("experiments")]
            if not ids:
                raise RuntimeError("Demo initialization failed")
        for target in (folder, prior):
            with _start(target, root) as query:
                state = query("environments")
                if state["settings"] != settings or state["templates"].get("trial") != example:
                    raise RuntimeError("Preferences or template lost after client replacement")
                if [e["id"] for e in query("experiments")] != ids:
                    raise RuntimeError("Experiment cache changed after client replacement")
                if not query(f"experiments/{ids[0]}/summary")["groups"]:
                    raise RuntimeError("Candidate cache lost after client replacement")
                print(
                    f"Client {state['version']}, protocol {state['protocol']}: retained template and {len(ids)} experiments"
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder", type=Path, help="Directory containing CryoXplorer or the Windows embedded interpreter"
    )
    parser.add_argument("--previous", type=Path, help="Optional previously unpacked client directory")
    args = parser.parse_args()
    verify(args.folder, args.previous)
