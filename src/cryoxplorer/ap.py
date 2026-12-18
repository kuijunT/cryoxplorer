"""Bound preparation/AP children; reuse science code and keep native memory out of formula workers."""

from __future__ import annotations

import ctypes
import json
import math
import os
import re
import resource
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from cryoxplorer.paths import contains_symlink
from cryoxplorer.records import now, write_json
from cryoxplorer.relaxation.config import RelaxationConfig

_ENVIRONMENT_FAILURE = re.compile(
    r"ModuleNotFoundError|ImportError|MemoryError|PermissionError|out of memory|FileNotFoundError|"
    r"UnpicklingError|PytorchStreamReader|JitPublicationUnsupported|_JitRequiredError"
)


def allocation_remaining() -> float | None:
    """Seconds usable before the Slurm worker's TERM warning and child cleanup."""
    if not os.environ.get("SLURM_JOB_ID"):
        return None
    end = os.environ.get("SLURM_JOB_END_TIME", "")
    if not end.isdecimal() or int(end) <= 0:
        return None
    return int(end) - time.time() - 65


def prepare_symmetrix_cache(environment: dict, work: Path) -> None:
    """Keep executable JIT artifacts on a private local filesystem and fail before model loading."""
    environment.setdefault("AIRSSPY_SYMMETRIX_CACHE", str(work.parent.parent / ".cache/models"))
    explicit = "SYMMETRIX_JIT_CACHE" in environment
    if not explicit:
        base = Path("/tmp") / f"cryoxplorer-{os.getuid()}"
        if base.is_symlink():
            raise PermissionError("Local cache root cannot be a symlink")
        base.mkdir(mode=0o700, exist_ok=True)
        if base.stat().st_uid != os.getuid() or stat.S_IMODE(base.stat().st_mode) != 0o700:
            raise PermissionError("Local cache root must be owned by this user with permissions 0700")
        environment["SYMMETRIX_JIT_CACHE"] = str(base / "symmetrix-jit")
    jit = Path(environment["SYMMETRIX_JIT_CACHE"]).expanduser().absolute()
    if contains_symlink(jit):
        raise PermissionError("Symmetrix JIT cache cannot contain a symlink")
    jit.mkdir(mode=0o700, parents=True, exist_ok=True)
    if jit.stat().st_uid != os.getuid() or stat.S_IMODE(jit.stat().st_mode) & 0o077:
        raise PermissionError("Symmetrix JIT cache must be owned by this user with permissions 0700")
    environment["SYMMETRIX_JIT_CACHE"] = str(jit)
    Path(environment["AIRSSPY_SYMMETRIX_CACHE"]).mkdir(mode=0o700, parents=True, exist_ok=True)
    # Symmetrix requires RENAME_NOREPLACE, which some NFS mounts do not implement.
    libc = ctypes.CDLL(None, use_errno=True)
    rename = libc.renameat2
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    with tempfile.TemporaryDirectory(prefix=".publish-probe-", dir=jit) as temporary:
        source, target = Path(temporary) / "source", Path(temporary) / "target"
        source.mkdir()
        if rename(-100, os.fsencode(source), -100, os.fsencode(target), 1) != 0:
            code = ctypes.get_errno()
            raise OSError(
                code,
                "Symmetrix JIT cache does not support atomic no-replace rename; "
                f"set SYMMETRIX_JIT_CACHE to a private local /tmp directory: {jit}",
            )


def command(record: dict, work: Path, operation: str, size: int) -> list[str]:
    if operation == "finalize":
        return [
            sys.executable,
            "-m",
            "cryoxplorer.generation.worker",
            str(work.parent.parent),
            work.parent.name,
            str(work),
            "--external-result",
        ]
    if operation == "prepare":
        runtime = record["spec"].get("generator_config", {}).get("runtime", {})
        if runtime.get("python"):
            return [
                runtime["python"],
                "-I",
                str(Path(__file__).parent / "generation/bridge.py"),
                str(work / "bridge-request.json"),
            ]
        return [
            sys.executable,
            "-m",
            "cryoxplorer.generation.worker",
            str(work.parent.parent),
            work.parent.name,
            str(work),
        ]
    config = RelaxationConfig(**record["spec"]["relaxation"])
    argv = [record["spec"]["ap_executable"], "run", operation]
    if operation == "search":
        batch = json.loads((work / "batch.json").read_text())
        argv.extend(["--seed", batch["formula"], "--nmax", str(size), "--walltime-buffer", "0"])
        if record["spec"]["mode"] == "generate":
            return [*argv, "--build-only", "--keep", "--workdir", str(work)]
    else:
        argv.extend(["--cell", "inputs/*.cell"])
        if os.environ.get("SLURM_JOB_ID"):
            # AIRSSpy's 300 s replay default can return success without processing any input.
            # The outer worker owns both the deadline and its TERM handler.
            argv.extend(["--walltime-buffer", "0"])
    argv.extend(["--code", "ml", "--keep", "--workdir", str(work), *config.command_options()])
    if operation == "relax" and config.backend == "torch_sim":
        argv.extend(["--batch-size", str(min(size, config.batch_size))])
    return argv


def active_process(work: Path) -> bool:
    try:
        record = json.loads((work / "process.json").read_text())
        proc = Path("/proc") / str(record["pid"])
        token = proc.joinpath("stat").read_text().rsplit(")", 1)[1].split()[19]
        return token == record["start_token"] and str(work).encode() in proc.joinpath("cmdline").read_bytes()
    except (OSError, ValueError, KeyError):
        return False


def _subreaper(enabled):
    """External workers may orphan group members; adopt them in the existing supervisor on Linux."""
    if not enabled:
        return None
    libc = ctypes.CDLL(None, use_errno=True)
    old = ctypes.c_int()
    if libc.prctl(37, ctypes.byref(old), 0, 0, 0) or libc.prctl(36, 1, 0, 0, 0):
        raise OSError(ctypes.get_errno(), "Cannot supervise external Generator descendants")
    return old.value


def _reap_generation_group(pgid, killed_at, grace=5.0):
    """Clean only this owned group, within its own termination grace period."""
    deadline = (killed_at if killed_at is not None else time.monotonic()) + grace
    try:
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    while True:
        try:
            pid, _ = os.waitpid(-pgid, os.WNOHANG)
            if pid:
                continue
        except ChildProcessError:
            return
        if time.monotonic() >= deadline:
            break
        time.sleep(0.02)
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    # Bound post-KILL reaping too, so an uninterruptible OS process cannot consume the outer deadline.
    deadline = time.monotonic() + 1
    while True:
        try:
            pid, _ = os.waitpid(-pgid, os.WNOHANG)
            if pid:
                continue
        except ChildProcessError:
            return
        if time.monotonic() >= deadline:
            raise RuntimeError("External Generator descendants did not exit after SIGKILL")
        time.sleep(0.02)


def execute(record: dict, work: Path, operation: str, size: int, cancelled, *, time_limit=None) -> dict:
    config = RelaxationConfig(**record["spec"]["relaxation"])
    argv = command(record, work, operation, size)
    generation = operation in {"prepare", "finalize"} or record["spec"]["mode"] == "generate"
    if generation:
        from cryoxplorer.generation.runtime import environment as generation_environment

        environment = generation_environment(record["spec"], for_core=operation == "finalize")
    else:
        environment = config.environment(for_relaxation=True)
    if (
        config.backend == "symmetrix"
        and operation not in {"prepare", "finalize"}
        and record["spec"]["mode"] != "generate"
    ):
        prepare_symmetrix_cache(environment, work)
        if record.get("optimize") and Path(argv[0]) == Path(sys.prefix) / "bin/ap":
            environment["CRYOX_CHECKPOINT_SHA256"] = next(iter(record["spec"]["model_hashes"].values()))
            environment["CRYOX_TRIAL"] = "1" if record.get("calibration") else "0"
            argv = [sys.executable, "-P", "-m", "cryoxplorer.optimization.bridge", *argv]
    from cryoxplorer.records import artifact_path, formula_paths

    part = record.get("unit", {}).get("part", 0)
    log_path = (
        work.parent / "generation.log"
        if operation in {"prepare", "finalize"} or record["spec"]["mode"] == "generate"
        else formula_paths(work.parent)[1] / (f"ap-{part}.log" if part else "ap.log")
    )
    if record["spec"]["mode"] != "generate" and operation not in {"prepare", "finalize"}:
        output, _ = formula_paths(work.parent)
        artifact_path(work.parent, log_path.relative_to(output).as_posix())
    log_path.parent.mkdir(parents=True, exist_ok=True)
    begin = time.monotonic()
    usage_start = resource.getrusage(resource.RUSAGE_CHILDREN)
    timeout = record["spec"]["candidate_timeout"] * size
    generation_timeout = record["spec"].get("generator_config", {}).get("runtime", {}).get("timeout")
    if generation and operation != "finalize" and generation_timeout is not None:
        timeout = generation_timeout
    limited_by_budget = time_limit is not None and time_limit < timeout
    timeout = min(timeout, time_limit) if time_limit is not None else timeout
    available = allocation_remaining()
    limited_by_slurm = available is not None and available <= timeout
    if available is not None:
        timeout = min(timeout, available)
    if timeout <= 0 or cancelled.is_set():
        reason = "interrupted" if cancelled.is_set() else ("slurm_time" if limited_by_slurm else "time_budget")
        outcome = dict(returncode=130, reason=reason, interrupted=True, elapsed_seconds=0.0, cpu_seconds=0.0)
        write_json(work / "exit.json", outcome)
        return outcome
    external = operation == "prepare" and bool(
        record["spec"].get("generator_config", {}).get("runtime", {}).get("python")
    )
    reason = ""
    interrupted = False
    killed_at = None
    peak_rss = 0
    optimization_seen = False
    with log_path.open("a", encoding="utf-8") as log:
        runtime = {
            key: environment.get(key)
            for key in (
                "OMP_NUM_THREADS",
                "MKL_NUM_THREADS",
                "KOKKOS_NUM_THREADS",
                "OMP_PROC_BIND",
                "CUDA_VISIBLE_DEVICES",
                "CRYOX_GENERATOR_DEVICE",
                "SYMMETRIX_BACKEND",
                "SYMMETRIX_JIT_CACHE",
                "AIRSSPY_SYMMETRIX_CACHE",
            )
        }
        log.write(
            json.dumps(
                {
                    "event": "ap_start",
                    "at": now(),
                    "command": argv,
                    "cpu_affinity": sorted(os.sched_getaffinity(0)),
                    "environment": runtime,
                }
            )
            + "\n"
        )
        log.flush()
        offset = log_path.stat().st_size
        # Trial output is disposable. Keep the full grace for production
        # workers, but do not spend five extra seconds on a cancelled trial.
        trial = bool(record.get("calibration"))
        grace = 0.1 if trial else 5.0
        subreaper = _subreaper(external or trial)
        try:
            process = subprocess.Popen(
                argv, cwd=work, env=environment, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
            )
        except OSError as error:
            if subreaper is not None:
                ctypes.CDLL(None).prctl(36, subreaper, 0, 0, 0)
            if not external:
                raise
            outcome = {
                "returncode": 127,
                "reason": "startup_error",
                "interrupted": False,
                "elapsed_seconds": time.monotonic() - begin,
                "cpu_seconds": 0,
            }
            log.write(f"External Generator startup_error: {error}\n")
            write_json(work / "exit.json", outcome)
            return outcome
        try:
            token = Path(f"/proc/{process.pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
        except OSError:
            token = ""
        write_json(work / "process.json", {"pid": process.pid, "start_token": token})
        try:
            with log_path.open(encoding="utf-8", errors="replace") as reader:
                reader.seek(offset)
                pending = ""
                while process.poll() is None:
                    # Consume only newly written log bytes, never the whole growing run log.
                    data = reader.read(65536)
                    pending = (pending + data)[-131072:]
                    if _ENVIRONMENT_FAILURE.search(pending):
                        reason = "environment_error"
                    for line in pending.splitlines():
                        if line.startswith(("FIRE:", "BFGS:")):
                            optimization_seen = True
                            try:
                                energy, force = map(float, line.split()[-2:])
                                if not math.isfinite(energy) or not math.isfinite(force) or abs(force) > 1e6:
                                    reason = "divergence"
                            except ValueError:
                                pass
                    pending = pending.rsplit("\n", 1)[-1]
                    if cancelled.is_set():
                        left = allocation_remaining()
                        reason, interrupted = "slurm_time" if left is not None and left <= 0 else "interrupted", True
                    elif not reason and limited_by_slurm and time.monotonic() - begin > timeout:
                        reason, interrupted = "slurm_time", True
                    elif not reason and time.monotonic() - begin > timeout:
                        reason = (
                            "time_budget"
                            if limited_by_budget
                            else (
                                "generation_timeout"
                                if generation and operation != "finalize" and generation_timeout is not None
                                else "candidate_timeout"
                            )
                        )
                        interrupted = limited_by_budget
                    if reason and killed_at is None:
                        try:
                            os.killpg(process.pid, signal.SIGTERM)
                        except ProcessLookupError:
                            pass
                        killed_at = time.monotonic()
                    if killed_at is not None and time.monotonic() - killed_at >= grace:
                        try:
                            os.killpg(process.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                    try:
                        status = Path(f"/proc/{process.pid}/status").read_text()
                        rss = int(next(line.split()[1] for line in status.splitlines() if line.startswith("VmRSS:")))
                        peak_rss = max(peak_rss, rss)
                    except (OSError, StopIteration):
                        pass
                    time.sleep(0.1)
            returncode = process.wait()
            # Very short-lived failures may exit before the first polling iteration.
            with log_path.open(encoding="utf-8", errors="replace") as reader:
                reader.seek(max(offset, log_path.stat().st_size - 131072))
                tail = reader.read()
            if not interrupted and _ENVIRONMENT_FAILURE.search(tail):
                reason = "environment_error"
            optimization_seen |= bool(re.search(r"^(?:FIRE|BFGS):", tail, re.MULTILINE))
            # Some AP versions suppress calculator exceptions while still returning zero.
            # Do not burn the attempt budget on an opaque failure before optimization began.
            formula = (
                work.parent.name
                if operation in {"prepare", "finalize"}
                else (json.loads((work / "batch.json").read_text())["formula"])
            )
            has_candidate = any(p.stem != formula for p in work.glob("*.cell"))
            expected = (
                [p.stem for p in (work / "inputs").glob("*.cell")]
                if operation == "relax"
                else [p.name.removesuffix("-orig.cell") for p in work.glob("*-orig.cell")]
            )
            has_result = any((work / f"{name}.res").is_file() for name in expected)
            if (
                operation not in {"prepare", "finalize"}
                and not reason
                and returncode == 0
                and record["spec"]["mode"] != "generate"
                and has_candidate
                and not optimization_seen
                and not has_result
            ):
                reason = "environment_error"
                log.write("AP produced no optimization evidence or result; refusing silent retries.\n")
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise
        finally:
            if subreaper is not None:
                try:
                    _reap_generation_group(process.pid, killed_at, grace)
                finally:
                    ctypes.CDLL(None).prctl(36, subreaper, 0, 0, 0)
        usage_end = resource.getrusage(resource.RUSAGE_CHILDREN)
        cpu_seconds = usage_end.ru_utime + usage_end.ru_stime - usage_start.ru_utime - usage_start.ru_stime
        outcome = {
            "returncode": returncode,
            "reason": reason,
            "interrupted": interrupted,
            "elapsed_seconds": round(time.monotonic() - begin, 6),
            "peak_rss_mb": peak_rss / 1024,
            "cpu_seconds": round(cpu_seconds, 6),
            "finished_at": now(),
            "log_offset": offset,
        }
        initialized = work / "initialization.json"
        if record.get("optimize") and initialized.is_file() and not initialized.is_symlink():
            outcome["initialization"] = json.loads(initialized.read_text())
            initialized.unlink()
        if record.get("calibration"):
            write_json(work.parent / "measurement.json", outcome)
            endpoints = work / "endpoints.json"
            if endpoints.is_file() and not endpoints.is_symlink():
                write_json(work.parent / "endpoints.json", json.loads(endpoints.read_text()))
        log.write(json.dumps({"event": "ap_end", **outcome}) + "\n")
    write_json(work / "exit.json", outcome)
    return outcome
