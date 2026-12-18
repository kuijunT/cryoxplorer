"""Isolated Linux worker-side sampler. No scientific imports, sockets or PID arguments.

The sampler follows only its own parent and its same-owner descendants. All times
are UTC Unix seconds, CPU usage is in logical cores and sizes are bytes.
"""

import json
import math
import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

INTERVAL = 5
RECENT = 30 * 60
METRICS = ("cpu", "rss", "sm", "vram")


def _stat(pid):
    """Read identity, waited-child-inclusive ticks and RSS for one Linux process."""
    folder = Path("/proc") / str(pid)
    if folder.stat().st_uid != os.getuid():
        raise PermissionError("Process owner changed")
    fields = (folder / "stat").read_text(errors="replace").rsplit(")", 1)[1].split()
    return int(fields[1]), int(fields[19]), sum(map(int, fields[11:15])), int(fields[21])


def _children(pid):
    # Linux attaches children to individual threads. A thread can vanish mid-scan.
    for folder in (Path("/proc") / str(pid) / "task").iterdir():
        try:
            yield from map(int, (folder / "children").read_text().split())
        except FileNotFoundError:
            continue


def process_tree(parent, started, sampler):
    """Follow validated edges only, excluding the sampler and all its helpers."""
    processes = {}
    pending = [(parent, None)]
    while pending:
        pid, expected = pending.pop()
        if pid == sampler or pid in processes:
            continue
        try:
            ppid, born, ticks, rss = _stat(pid)
            if expected is None:
                if born != started:
                    raise ProcessLookupError("Worker identity changed")
            elif ppid != expected or born < processes[expected][0]:
                continue
            children = list(_children(pid))
            if _stat(pid)[:2] != (ppid, born):
                continue
        except (OSError, IndexError, ValueError):
            if expected is None:
                raise
            continue
        processes[pid] = (born, ticks, rss)
        pending.extend((child, pid) for child in children)
    if parent not in processes or _stat(parent)[1] != started:
        raise ProcessLookupError("Worker exited")
    return processes


def _parse_gpu(output, verified):
    """Return busiest attributable SM percent and distinct (GPU, PID) framebuffer bytes."""
    devices = {}
    columns = {}
    for line in output.splitlines():
        fields = line.lstrip("# ").split()
        if "pid" in fields and "gpu" in fields:
            columns = {name: i for i, name in enumerate(fields)}
        elif columns and len(fields) > columns["pid"] and fields[columns["pid"]].isdigit():
            pid = int(fields[columns["pid"]])
            if pid not in verified:
                continue
            device = fields[columns["gpu"]]
            if not device.isdigit():
                continue
            readings = {}
            for key in ("sm", "fb"):
                if key in columns and len(fields) > columns[key] and fields[columns[key]].isdigit():
                    readings[key] = int(fields[columns[key]])
            devices[device, pid] = readings
    sm = [r["sm"] for r in devices.values() if "sm" in r and r["sm"] <= 100]
    memory = [r["fb"] for r in devices.values() if "fb" in r]
    vram = sum(memory) * 2**20 if memory and len(memory) == len(devices) else None
    return max(sm, default=None), vram, {pair[0] for pair in devices}


def _nvidia(program, *args):
    try:
        return subprocess.check_output([program, *args], stderr=subprocess.DEVNULL, text=True, timeout=2)
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return ""


def gpu_usage(program, processes, parent, started):
    """Recheck process start ticks after the driver query to exclude recycled PIDs."""
    output = _nvidia(program, "pmon", "-c", "1", "-s", "um")
    fallback = ""
    if "fb" not in output:
        fallback = _nvidia(
            program, "--query-compute-apps=gpu_uuid,pid,used_gpu_memory", "--format=csv,noheader,nounits"
        )
    # The calibration supervisor samples from a thread. Only a separate
    # sampler process should exclude its own PID from the worker's tree.
    observer = os.getpid()
    current = process_tree(parent, started, observer if observer != parent else -1)
    verified = {pid for pid, row in processes.items() if pid in current and current[pid][0] == row[0]}
    sm, vram, devices = _parse_gpu(output, verified)
    if fallback and vram is None:
        memory = {}
        for line in fallback.splitlines():
            fields = [value.strip() for value in line.split(",")]
            if len(fields) == 3 and fields[1].isdigit() and int(fields[1]) in verified and fields[2].isdigit():
                memory[fields[0], fields[1]] = int(fields[2])
        vram = sum(memory.values()) * 2**20 if memory else None
    return sm, vram, devices


def _combine(points, start):
    """Reduce adjacent intervals while preserving aligned RSS/VRAM observations."""
    result = {
        "seq": points[-1]["seq"],
        "time": start,
        "dt": sum(point["dt"] for point in points),
        "weights": {},
        "peaks": {},
        "slots": [],
    }
    for key in METRICS:
        rows = [(p[key], p.get("weights", {}).get(key, p["dt"])) for p in points if p[key] is not None]
        seconds = sum(weight for value, weight in rows)
        result["weights"][key] = seconds
        result[key] = sum(value * weight for value, weight in rows) / seconds if seconds else None
        result["peaks"][key] = max(
            (p.get("peaks", {}).get(key, p[key]) for p in points if p[key] is not None), default=None
        )
    for point in points:
        if "slots" in point:
            for offset, *slot in point["slots"]:
                result["slots"].append([round(point["time"] - start + offset, 6), *slot])
            continue
        result["slots"].append(
            [round(point["time"] - start, 6), round(point["dt"], 6), point["rss"], point["sm"], point["vram"]]
        )
    return result


def minute(points):
    """Seal complete minutes using the actual valid duration for each metric."""
    return _combine(points, math.floor(points[0]["time"] / 60) * 60)


def _encode(data):
    return (json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _replace(path, content):
    """Commit after all bytes have been written, preserving the previous checkpoint on error."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(content)
            stream.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def _append(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "ab") as stream:
        stream.write(_encode(data))
        return stream.tell()


def record(folder, state, recent, point):
    """Append a sample. Seal whole minutes older than 30 minutes before publishing a cursor."""
    recent.append(point)
    cutoff = (state["through"] - RECENT) // 60 * 60
    sealed = False
    while recent and recent[0]["time"] < cutoff:
        boundary = (recent[0]["time"] // 60 + 1) * 60
        batch = []
        while recent and recent[0]["time"] < boundary:
            batch.append(recent.pop(0))
        state["archive_bytes"] = _append(folder / "minutes.jsonl", minute(batch))
        state["sealed"] = batch[-1]["seq"]
        sealed = True
    if sealed:
        _replace(folder / "timeline.jsonl", b"".join(map(_encode, recent)))
    else:
        _append(folder / "timeline.jsonl", point)
    for metric in ("rss", "vram"):
        if point[metric] is not None:
            key = f"peak_{metric}"
            peak = point.get("peaks", {}).get(metric, point[metric])
            state[key] = max(state.get(key, 0), peak)
    if point["sm"] is not None:
        seconds = point.get("weights", {}).get("sm", point["dt"])
        state["sm_seconds"] += seconds
        state["sm_integral"] += seconds * point["sm"]
    state["sampled"] += point["dt"]
    state["seq"] = point["seq"]
    _replace(folder / "summary.json", _encode(state))


def collect(config, stream):
    """Use a pipe for lifetime and final CPU accounting, independent of the SSH connection."""
    folder = Path(config.pop("folder"))
    parent = os.getppid()
    started = config.pop("started")
    initial_ticks = config.pop("ticks")
    begin = config.pop("monotonic")
    if parent != config.pop("parent"):
        return
    clock = os.sysconf("SC_CLK_TCK")
    page = os.sysconf("SC_PAGE_SIZE")
    program = shutil.which("nvidia-smi") if config["uses_gpu"] else None
    previous_cpu = 0.0
    previous = config["start"]
    state: dict = dict(
        config,
        through=previous,
        end=None,
        cpu_seconds=0,
        seq=0,
        sealed=0,
        archive_bytes=0,
        sampled=0.0,
        sm_integral=0.0,
        sm_seconds=0.0,
        status="RUNNING",
        gpu_names=[],
    )
    recent = []
    pending = []
    # Short CUDA contexts can start and finish inside one 5 s interval. Fold
    # driver observations into the same 5 s publication cadence as CPU jobs.
    resolution = 1 if program else INTERVAL
    _replace(folder / "summary.json", _encode(state))
    while True:
        deadline = (math.floor(previous / resolution) + 1) * resolution
        # Avoid a tiny first bucket just before a tick boundary.
        if deadline - previous < 0.1:
            deadline += resolution
        timeout = max(0, deadline - state["start"] - (time.monotonic() - begin))
        finished = bool(select.select([stream], [], [], timeout)[0])
        message = stream.readline() if finished else None
        final = json.loads(message) if message else None
        if final:
            stamp = state["start"] + final["elapsed"]
        else:
            stamp = state["start"] + time.monotonic() - begin
            if abs(stamp - deadline) < 0.1:
                stamp = deadline
        elapsed = max(0.0, stamp - previous)
        # Long suspension or a missed tick is a gap, not a measurement spanning that gap.
        dt = min(resolution, elapsed) if elapsed > resolution * 1.5 else elapsed
        if pending and elapsed > dt:
            record(folder, state, recent, _combine(pending, pending[0]["time"]))
            pending.clear()
        if finished:
            state.update(end=stamp, status=final["status"] if final else "INTERRUPTED")
        rss = sm = vram = cpu = None
        try:
            processes = process_tree(parent, started, os.getpid())
            cpu = (sum(row[1] for row in processes.values()) - initial_ticks) / clock
            rss = sum(row[2] for row in processes.values()) * page
            if program and not finished:
                sm, vram, devices = gpu_usage(program, processes, parent, started)
                if devices and not state["gpu_names"]:
                    names = _nvidia(program, "--query-gpu=index,name", "--format=csv,noheader")
                    state["gpu_names"] = [
                        line.partition(",")[2].strip()
                        for line in names.splitlines()
                        if line.partition(",")[0] in devices
                    ]
        except (OSError, IndexError, ValueError):
            if os.getppid() != parent:
                finished = True
                state.update(status="INTERRUPTED", end=stamp)
        if final:
            cpu = final["cpu_seconds"]
        rate = None
        if cpu is not None and cpu >= state["cpu_seconds"]:
            if elapsed and elapsed == dt and previous_cpu is not None:
                rate = (cpu - previous_cpu) / elapsed
            previous_cpu = cpu
            state["cpu_seconds"] = cpu
        else:
            # Avoid charging the next 5-second interval for work across a missing sample.
            previous_cpu = None
        if final and cpu is not None and cpu < state["cpu_seconds"]:
            # getrusage omits descendants whose parent exited before reaping them.
            # Allow one tick per /proc counter for differences in precision.
            if state["cpu_seconds"] - cpu > 4 / clock:
                state.update(cpu_incomplete=True, final_cpu_seconds=cpu)
            else:
                state["cpu_seconds"] = cpu
        state["through"] = stamp
        if dt or not state["seq"]:
            point = dict(seq=state["seq"] + 1, time=stamp - dt, dt=dt, cpu=rate, rss=rss, sm=sm, vram=vram)
            pending.append(point)
        publish = finished or math.floor(stamp / INTERVAL) != math.floor(previous / INTERVAL)
        if pending and publish:
            point = _combine(pending, pending[0]["time"]) if len(pending) > 1 else pending[0]
            record(folder, state, recent, point)
            pending.clear()
        elif finished:
            _replace(folder / "summary.json", _encode(state))
        if finished:
            return
        previous = stamp


if __name__ == "__main__":
    # The worker creates a private pipe and an empty private output directory.
    # Slurm can signal the entire cgroup during cancellation. The worker handles
    # that signal and closes our pipe after sending the final CPU counters.
    signal.signal(signal.SIGTERM, lambda *_: None)
    collect(json.loads(sys.stdin.buffer.readline()), sys.stdin.buffer)
