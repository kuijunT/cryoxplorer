"""Exercise a native, extracted client across installation, replacement and rollback."""

import argparse
import ctypes
import json
import os
import re
import secrets
import shutil
import signal
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing, contextmanager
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


def _large_demo(path: Path):
    """Grow only the verifier's tutorial database, outside the timed launch."""
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        uid, entry, state = db.execute(
            "SELECT id,entry,state FROM experiment WHERE environment='demo' ORDER BY rowid LIMIT 1"
        ).fetchone()
        data = json.loads(entry)
        for i in range(256):
            clone = f"{i:032x}"
            data.update(id=clone, run_id=clone, run_dir=f"demo://{clone}", name=f"Startup sample {i}")
            db.execute(
                "INSERT INTO experiment(id,environment,entry,state,incomplete) VALUES (?,'demo',?,?,0)",
                (clone, json.dumps(data), state),
            )
            db.execute(
                """INSERT INTO candidate
                SELECT lower(hex(randomblob(16))),?,task,composition,attempt,candidate,status,enthalpy,atoms,
                       committed,checksum,trajectory,initial,result FROM candidate WHERE experiment=?""",
                (clone, uid),
            )
        if db.execute("SELECT count(*) FROM candidate").fetchone()[0] < 100_000:
            raise RuntimeError("Startup fixture needs at least 100,000 candidates")


def _startup_metrics(start, marks):
    """Convert shared Windows performance counter readings to milliseconds."""

    def elapsed(end, begin=None):
        delta = marks[end] - (marks[begin] if begin else start)
        if delta < 0:
            raise RuntimeError(f"Unexpected startup event order at {end}")
        return round(delta / 1e6, 2)

    if "splash_failed" in marks or "splash_shown" not in marks:
        raise RuntimeError("The native startup window did not paint")
    if not start <= marks["splash_shown"] <= marks["shown"] <= marks["interactive"]:
        raise RuntimeError("The splash did not precede the visible, usable window")
    if max(marks["renderer_initialized"], marks["server_ready"]) > marks["before_show"]:
        raise RuntimeError("Window created before the renderer and API were ready")
    return {
        "entry": elapsed("entry"),
        "splash": elapsed("splash_shown"),
        "launcher": elapsed("launcher_imported", "entry"),
        "api_import": elapsed("backend_imported", "backend_start"),
        "app": elapsed("app_created", "backend_imported"),
        "quick_check": round(marks["quick_check_ns"] / 1e6, 2),
        "server_ready": elapsed("server_ready"),
        "webview_python": elapsed("webview_imported", "webview_import"),
        "dotnet_renderer": elapsed("renderer_initialized", "webview_start"),
        "window": elapsed("shown"),
        "splash_dismissal": elapsed("splash_closed", "shown"),
        "webview_first_request": elapsed("webview_request", "before_show"),
        "webview_navigation": elapsed("navigation_complete", "before_show"),
        "page_loaded": elapsed("page_loaded"),
        "interactive": elapsed("interactive"),
    }


def _time_desktop(folder: Path, variant: str):
    """Use one isolated profile for the welcome screen, repeat launch and large cache."""
    with tempfile.TemporaryDirectory(prefix="cryox-desktop-") as tmp:
        report = Path(tmp) / "startup.json"
        command = [str(folder / "CryoXplorer.exe"), "--self-test", "--timings"]
        for scenario in ("first", "repeat", "large"):
            if scenario == "large":
                _large_demo(Path(tmp) / "demo/cache.sqlite3")
            start = time.perf_counter_ns()
            with subprocess.Popen(command, cwd=tmp) as child:
                spawned = time.perf_counter_ns()
                try:
                    if child.wait(timeout=100):
                        raise RuntimeError(f"Desktop self-test failed for {variant}/{scenario}: {child.returncode}")
                finally:
                    if child.poll() is None:
                        child.kill()
            metrics = _startup_metrics(start, json.loads(report.read_text(encoding="ascii")))
            metrics["exe_spawn"] = round((spawned - start) / 1e6, 2)
            report.unlink()
            # Publish misses for comparison. Loaded CI runners are noisy performance hosts.
            targets = {"splash": 500, "splash_dismissal": 100, "interactive": 4000 if scenario == "first" else 2000}
            missed = [key for key, limit in targets.items() if metrics[key] > limit]
            print(
                json.dumps({"build": variant, "scenario": scenario, "ms": metrics, "above_target": missed}), flush=True
            )


def _verify_askpass(folder: Path):
    """Exercise the packaged native dialogs without connecting to a host or using credentials."""
    if os.name != "nt":
        raise RuntimeError("Requires Windows")
    user = ctypes.WinDLL("user32")
    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateEventW.restype = user.FindWindowW.restype = user.FindWindowExW.restype = ctypes.c_void_p
    helper = folder / "_runtime/CryoXplorer-Askpass.exe"
    fingerprint = "SHA256:" + "a" * 43
    question = (
        "The authenticity of host 'fixture' can't be established.\n"
        f"ED25519 key fingerprint is {fingerprint}.\n"
        "Are you sure you want to continue connecting (yes/no/[fingerprint])? "
    )
    for trust in (True, False):
        name = "fixture-" + secrets.token_hex(16)
        event = "Local\\CryoXplorer-" + name
        handle = ctypes.c_void_p(kernel.CreateEventW(None, True, False, event))
        if not handle.value:
            raise RuntimeError("Could not create SSH test event")
        env = dict(
            os.environ,
            CRYOX_SSH_CANCEL=event,
            CRYOX_SSH_HOST=name,
            CRYOX_SSH_OWNER=str(os.getpid()),
            CRYOX_SSH_LANGUAGE="en" if trust else "zh",
            CRYOX_SSH_THEME="light" if trust else "dark",
        )
        env.pop("SSH_ASKPASS_PROMPT", None)
        try:
            with subprocess.Popen(
                [str(helper), question if trust else "Verification code:"],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW,
            ) as child:
                try:
                    deadline = time.monotonic() + 15
                    while child.poll() is None and time.monotonic() < deadline:
                        dialog = ctypes.c_void_p(user.FindWindowW(None, "CryoXplorer  ·  SSH  ·  " + name))
                        if dialog.value and user.IsWindowVisible(dialog):
                            if not trust:
                                kernel.SetEvent(handle)
                                break
                            button = ctypes.c_void_p(user.FindWindowExW(dialog, None, None, "Trust and connect"))
                            if button.value:
                                user.PostMessageW(button, 0x00F5, 0, 0)  # BM_CLICK on this fixture only
                                break
                        time.sleep(0.1)
                    else:
                        raise RuntimeError("Packaged SSH dialog failed to open")
                    answer, errors = child.communicate(timeout=10)
                    if errors or (child.returncode, answer) != ((0, b"yes\n") if trust else (1, b"")):
                        raise RuntimeError("Unexpected SSH answer or cancellation behavior")
                finally:
                    kernel.SetEvent(handle)
                    if child.poll() is None:
                        child.kill()
        finally:
            kernel.CloseHandle(handle)
    print("Native SSH fingerprint and cancellation checks passed.")


def _compare_startup(folder: Path):
    """Compare identical sources with and without the prebuilt bytecode, keeping the ZIP read-only."""
    if not (folder / "_runtime/__pycache__/_cryox_splash.cpython-314.pyc").is_file():
        raise RuntimeError("Expected a precompiled desktop package")
    _time_desktop(folder, "precompiled")
    with tempfile.TemporaryDirectory(prefix="cryox-compare-") as tmp:
        source = Path(tmp)
        shutil.copyfile(folder / "CryoXplorer.exe", source / "CryoXplorer.exe")
        shutil.copytree(folder / "_runtime", source / "_runtime", ignore=shutil.ignore_patterns("__pycache__"))
        _time_desktop(source, "source")


def verify(folder: Path, previous: Path | None = None, *, startup=False):
    """Boot clean, save a template and preference, and check both directions of client replacement."""
    executable = folder.resolve() / "CryoXplorer.exe"
    if os.name == "nt" and executable.is_file():
        _verify_askpass(executable.parent)
    if startup:
        if os.name != "nt" or not executable.is_file():
            raise ValueError("--startup requires the extracted Windows desktop package on Windows")
        _compare_startup(executable.parent)
    elif os.name == "nt" and executable.is_file():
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
    parser.add_argument(
        "--startup", action="store_true", help="Compare native Windows startup with and without bytecode"
    )
    args = parser.parse_args()
    verify(args.folder, args.previous, startup=args.startup)
