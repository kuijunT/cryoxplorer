"""Sampling isolation, scheduler identity, resource compaction and degraded operation."""

import io
import json
import os
import subprocess
import sys
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest

from cryoxplorer.agent import accounting, monitor, node, sampler, usage
from cryoxplorer.agent.resources import Resources
from cryoxplorer.agent.service import Agent
from cryoxplorer.slurm import scheduler
from cryoxplorer.store import write_json


def test_discovery_only_reads_known_locations(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", "/usr/bin")
    monkeypatch.setattr(node, "snapshot", lambda: {"host": "login"})
    for name in (".Structure-search", "miniconda3/envs/b", "other/project", "custom env"):
        entry = tmp_path / name / "bin/cryox"
        entry.parent.mkdir(parents=True)
        entry.write_text("#!/bin/sh\nexit 1\n")
        entry.chmod(0o700)
    data = node.discover()
    assert data["node"]["host"] == "login"
    assert set(data["environments"]) == {"~/.Structure-search", "~/miniconda3/envs/b"}
    monkeypatch.setenv("PATH", str(tmp_path / ".Structure-search/bin"))
    assert node.discover()["environments"][:2] == ["", "~/.Structure-search"]
    assert node._entry("~/custom env") == str(tmp_path / "custom env/bin/cryox")
    (tmp_path / "custom env/bin").chmod(0o777)
    with pytest.raises(PermissionError):
        node._entry("~/custom env")
    with pytest.raises(FileNotFoundError):
        node._entry("~/missing")
    for invalid in ("~/custom env/bin/../", "x", "/tmp/a;echo", "~other", "a\nb", False, "/" + "x" * 513):
        with pytest.raises(ValueError):
            node._entry(invalid)


def test_standalone_probe_only_allows_fixed_operations(monkeypatch):
    def envelope(op, data=None):
        return json.dumps({"version": 1, "op": op, "data": data or {}, "request_id": "a"}) + "\n"

    raw = envelope("shell", {"cmd": "anything"}) + envelope("activate", {"directory": "unsafe"}) + envelope("node")
    monkeypatch.setattr(node.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(raw.encode())))
    monkeypatch.setattr(node, "snapshot", lambda: {"host": "example"})
    capture = io.StringIO()
    monkeypatch.setattr(node.sys, "stdout", capture)
    node._serve()
    replies = list(map(json.loads, capture.getvalue().splitlines()))
    assert len(replies) == 3 and "error" in replies[0] and "error" in replies[1]
    assert replies[-1]["result"] == {"host": "example"}


def test_visible_node_cpu_memory_and_cgroup(tmp_path, monkeypatch):
    fake = {
        "/proc/cpuinfo": "model name : Worker 42",
        "/proc/meminfo": "MemTotal: 1024 kB\nMemAvailable: 500 kB\n",
        "/proc/self/cgroup": "0::/parent/child",
        "/sys/fs/cgroup/parent/child/memory.max": "max",
        "/sys/fs/cgroup/parent/memory.max": "400000",
        "/sys/fs/cgroup/parent/memory.current": "4000",
        "/sys/fs/cgroup/parent/cpu.max": "150000 100000",
        "/sys/fs/cgroup/parent/child/cpu.max": "200000 100000",
    }
    ticks = iter(["cpu0 1 0 0 99\ncpu1 10 0 0 0", "cpu0 6 0 0 114\ncpu1 300 0 0 0"])
    monkeypatch.setattr(
        node, "_read", lambda path: next(ticks) if str(path) == "/proc/stat" else fake.get(str(path), "")
    )
    monkeypatch.setattr(node.os, "sched_getaffinity", lambda pid: {0})
    monkeypatch.setattr(node.shutil, "which", lambda tool: None)
    result = node.snapshot(tmp_path / "future/project")
    assert result["busy"] == 25 and result["cores"] == 1 and result["cpu_limit"] == 1.5
    assert result["cpu"] == "Worker 42" and result["disk_free"] and not (tmp_path / "future").exists()
    assert result["memory"] == 1024**2 and result["available"] == 500 * 1024
    assert result["memory_limit"] == 400000 and result["memory_current"] == 4000
    assert result["gpus"] == [] and result["gpu_status"] == "no_driver"


def test_node_gpu_visibility_and_unavailable_driver(monkeypatch):
    monkeypatch.setattr(node.shutil, "which", lambda tool: "/trusted/nvidia-smi")
    for key in ("SLURM_STEP_GPUS", "NVIDIA_VISIBLE_DEVICES", "SLURM_JOB_GPUS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "GPU-bbb")
    readings = "0, GPU-aaa, A, 99, 9000, 12000\n1, GPU-bbb, B, [N/A], 500, 12000\n"
    monkeypatch.setattr(node.subprocess, "check_output", lambda *a, **kw: readings)
    devices, reason = node._gpus()
    assert reason is None and len(devices) == 1
    assert devices[0]["used"] == 500 * 2**20 and devices[0]["utilization"] is None
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "")
    assert node._gpus() == ([], "not_visible")
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0")
    monkeypatch.setenv("SLURM_STEP_GPUS", "4")
    assert node._gpus() == ([], "not_visible")
    monkeypatch.setattr(node.subprocess, "check_output", lambda *a, **kw: readings.splitlines()[0])
    assert node._gpus()[0][0]["name"] == "A"

    def unavailable(*args, **kwargs):
        raise subprocess.TimeoutExpired("nvidia-smi", 3)

    monkeypatch.setattr(node.subprocess, "check_output", unavailable)
    assert node._gpus() == ([], "unavailable")


def test_no_cross_experiment_processes_or_recycled_pids(monkeypatch):
    # PPID, start ticks, CPU ticks and RSS pages. PID 2 is the monitor itself.
    table = {
        1: (0, 10, 20, 30),
        2: (1, 11, 50, 60),
        3: (1, 12, 40, 60),
        4: (3, 13, 60, 70),
        5: (99, 17, 200, 100),
        6: (1, 9, 70, 90),
        8: (2, 12, 1, 2),
    }

    def read(pid):
        if pid == 7:
            raise PermissionError("other user")
        return table[pid]

    monkeypatch.setattr(sampler, "_stat", read)
    monkeypatch.setattr(sampler, "_children", lambda pid: {1: [2, 3, 5, 6, 7], 2: [8], 3: [4]}.get(pid, []))
    tree = sampler.process_tree(1, 10, 2)
    assert set(tree) == {1, 3, 4}
    assert sum(row[1] for row in tree.values()) == 120
    with pytest.raises(ProcessLookupError):
        sampler.process_tree(1, 12, 2)


def test_process_gpu_attribution_not_whole_device_or_sum(monkeypatch):
    output = (
        "# gpu pid type sm mem enc dec jpg ofa fb ccpm command\n"
        "# Idx # C/G % % % % % % MB MB name\n"
        "0 100 C 52 2 0 0 0 0 300 0 solver\n0 200 C 62 5 0 0 0 0 400 0 other\n"
        "1 300 C 35 0 0 0 0 0 200 0 solver\n1 500 C 99 0 0 0 0 0 900 0 foreign\n"
    )
    assert sampler._parse_gpu(output, {100, 300}) == (52, 500 * 2**20, {"0", "1"})
    assert sampler._parse_gpu("# gpu pid sm fb\n0 100 - -", {100}) == (None, None, {"0"})
    before = {100: (3, 0, 0), 200: (5, 0, 0), 300: (7, 0, 0)}
    after = {100: (3, 0, 0), 200: (6, 0, 0)}
    monkeypatch.setattr(sampler, "process_tree", lambda *args: after)
    monkeypatch.setattr(sampler, "_nvidia", lambda *args: output)
    assert sampler.gpu_usage("gpu", before, 1, 2) == (52, 300 * 2**20, {"0"})
    monkeypatch.setattr(sampler, "_nvidia", lambda _, arg, *args: "" if arg == "pmon" else "a, 100, 170\nb, 200, 200")
    assert sampler.gpu_usage("gpu", before, 1, 2) == (None, 170 * 2**20, set())


def _series(tmp_path, length=390):
    uid, instance = uuid4().hex, uuid4().hex
    entry = {"systems": ["Si"], "settings": {}, "id": uid, "config_hash": "abc", "imported": False}
    folder = tmp_path / "resources/0" / instance
    folder.mkdir(parents=True)
    state = dict(
        experiment=uid,
        instance=instance,
        index=0,
        task="Si",
        start=0,
        status="RUNNING",
        job=None,
        cpu_seconds=1,
        sampled=0,
        sm_integral=0,
        sm_seconds=0,
        archive_bytes=0,
        sealed=0,
        seq=0,
        end=None,
    )
    recent = []
    for i in range(length):
        state["through"] = (i + 1) * 5
        point = dict(time=i * 5, dt=5, cpu=0.5, rss=i, sm=75 if i % 2 else None, vram=3, seq=i + 1)
        sampler.record(folder, state, recent, point)
    return entry, folder, state


def test_compact_reconnect_and_incremental_page(tmp_path, monkeypatch):
    entry, folder, state = _series(tmp_path)
    assert (folder / "minutes.jsonl").is_file()
    assert state["sealed"] == 24
    assert len((folder / "timeline.jsonl").read_text().splitlines()) == 366
    monkeypatch.setattr(usage, "PAGE", 1)
    rows, cursor = [], {}
    for page_size in [1, 1, 180, 200]:
        monkeypatch.setattr(usage, "PAGE", page_size)
        page = usage.read_usage(tmp_path, tmp_path, entry, {"cursor": cursor}, {})
        item = page["items"][0]
        cursor[folder.name] = item["cursor"]
        rows.extend(item["points"])
    assert not page["more"]
    assert rows[0]["weights"]["sm"] == 30
    assert rows[0]["peaks"]["rss"] == 11 and rows[0]["rss"] == 5.5
    assert len(rows) == 368 and sum(p["dt"] for p in rows) == 1950
    assert not usage.read_usage(tmp_path, tmp_path, entry, {"cursor": cursor}, {})["items"]
    with pytest.raises(ValueError, match="truncated"):
        usage.read_usage(tmp_path, tmp_path, entry, {"cursor": {folder.name: {"seq": 10000}}}, {})
    assert json.loads((folder.parents[1] / "summary.json").read_text())["elapsed"] == 1950


def test_weighted_coverage_preserves_nulls():
    rows = [
        dict(seq=1, time=1, dt=2, cpu=1, rss=4, sm=None, vram=None),
        dict(seq=2, time=3, dt=4, cpu=4, rss=10, sm=15, vram=None),
    ]
    minute = sampler.minute(rows)
    assert minute["cpu"] == 3 and minute["rss"] == 8
    assert minute["weights"]["sm"] == 4 and minute["sm"] == 15 and minute["vram"] is None


def test_driver_samples_survive_both_five_second_and_minute_reduction():
    groups = []
    for i in range(12):
        points = [
            dict(seq=i + 1, time=i * 5 + j, dt=1, cpu=2, rss=5, sm=80 if j == 1 else None, vram=2 + j) for j in range(5)
        ]
        groups.append(sampler._combine(points, i * 5))
    minute = sampler.minute(groups)
    assert minute["weights"]["sm"] == 12 and minute["sm"] == 80
    assert minute["peaks"]["vram"] == 6 and minute["vram"] == 4
    assert [slot[0] for slot in minute["slots"]] == list(range(60))
    assert usage._point(sampler._encode(minute), 0, 12) == minute


def test_reject_symlinks_and_mismatched_identity(tmp_path):
    entry, folder, state = _series(tmp_path, 1)
    path = folder / "summary.json"
    write_json(path, {**state, "task": "Ge"})
    with pytest.raises(ValueError, match="identity"):
        usage.read_usage(tmp_path, tmp_path, entry, {}, {})
    write_json(path, {**state, "cpu_incomplete": "false"})
    with pytest.raises(ValueError, match="identity"):
        usage.read_usage(tmp_path, tmp_path, entry, {}, {})
    path.unlink()
    path.symlink_to(tmp_path / "forbidden")
    with pytest.raises(ValueError, match="symbolic"):
        usage.read_usage(tmp_path, tmp_path, entry, {}, {})
    assert usage.read_usage(tmp_path, tmp_path, {**entry, "imported": True}, {}, {})["warnings"] == ["history"]


def test_monitor_failure_never_replaces_scientific_exception(tmp_path, monkeypatch):
    root = tmp_path / "runs" / uuid4().hex
    write_json(tmp_path / ".cryoxplorer" / root.name / "entry.json", {})

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(monitor, "_launch", fail)
    with monitor.monitor(root, "Si", {}) as outcome:
        outcome["status"] = "DONE"
    with pytest.raises(RuntimeError, match="scientific"):
        with monitor.monitor(root, "Si", {}):
            raise RuntimeError("scientific failure")
    monkeypatch.setattr(monitor, "_launch", lambda *args: (object(), time.monotonic(), 0))
    monkeypatch.setattr(monitor, "_send", fail)
    monkeypatch.setattr(monitor, "_reap", fail)
    with monitor.monitor(root, "Si", {}):
        pass


@pytest.mark.parametrize("final_cpu", [1.0, 4 - 1 / os.sysconf("SC_CLK_TCK"), 5.0])
def test_final_cpu_counter_cannot_erase_sampled_descendants(tmp_path, monkeypatch, final_cpu):
    """A timed-out subprocess may exit before reaping its own children."""
    entry, folder, config = _series(tmp_path, length=0)
    config.update(
        start=100,
        uses_gpu=False,
        parent=os.getppid(),
        started=1,
        ticks=0,
        monotonic=0,
        folder=str(folder),
    )
    stream = io.BytesIO(json.dumps(dict(status="DONE", elapsed=7, cpu_seconds=final_cpu)).encode())
    ready = iter([[], [stream]])
    monkeypatch.setattr(sampler, "select", SimpleNamespace(select=lambda *args: (next(ready), [], [])))
    monkeypatch.setattr(sampler, "time", SimpleNamespace(monotonic=lambda: 5))
    monkeypatch.setattr(sampler, "process_tree", lambda *args: {1: (1, 4 * os.sysconf("SC_CLK_TCK"), 1)})
    sampler.collect(config, stream)
    page = usage.read_usage(tmp_path, tmp_path, entry, {}, {})
    item = page["items"][0]
    state = item["summary"]
    rollup = json.loads((tmp_path / "resources/summary.json").read_text())
    assert item["points"][0]["cpu"] == 0.8
    if final_cpu == 1:
        assert state["cpu_seconds"] == 4 and state["cpu_incomplete"]
        assert state["final_cpu_seconds"] == final_cpu
        assert item["points"][-1]["cpu"] is None
        assert rollup["cpu_seconds"] is None and rollup["cpu_seconds_lower_bound"] == 4
    else:
        assert not state.get("cpu_incomplete")
        assert state["cpu_seconds"] == rollup["cpu_seconds"] == final_cpu
        assert rollup.get("cpu_seconds_lower_bound") is None


def test_real_sidecar_short_task_and_exit(tmp_path):
    parent = os.getpid()
    _, started, ticks, _ = sampler._stat(parent)
    config = dict(
        folder=str(tmp_path),
        parent=parent,
        started=started,
        ticks=ticks,
        monotonic=time.monotonic(),
        uses_gpu=False,
        start=time.time(),
    )
    proc = subprocess.run(
        [sys.executable, "-I", "-S", sampler.__file__],
        input=json.dumps(config) + "\n" + json.dumps(dict(status="FAILED", elapsed=0.04, cpu_seconds=0.012)) + "\n",
        text=True,
        timeout=5,
        check=False,
    )
    assert not proc.returncode
    state = json.loads((tmp_path / "summary.json").read_text())
    assert state["cpu_seconds"] == 0.012 and state["peak_rss"] > 0 and state["seq"] == 1
    assert state["end"] == pytest.approx(state["start"] + 0.04, abs=1e-6)
    assert state["status"] == "FAILED"


def test_slurm_owner_array_offsets_and_no_double_accounting(tmp_path):
    uid = "a" * 32
    command = ["sbatch", "--job-name=cryox-aaaaaaaa", str(tmp_path / "worker.sbatch"), str(tmp_path), "1000"]
    path = tmp_path / "submissions/first.json"
    save = {"job_id": "324", "indices": [1000, 1002], "offset": 1000, "command": command}
    write_json(path, save)
    jobs = accounting.submissions(tmp_path, uid)
    assert jobs == {"324_0": 1000, "324_2": 1002}
    sample = (
        "324_2|COMPLETED|cryox-aaaaaaaa|research|200|1-00:02:30.5|cpu=6,gres/gpu=2,mem=10G|"
        "2026-12-17T10:00:00|2026-12-17T10:02:00|2026-12-17T10:05:20|gpu-1|00:00:00|"
    )
    lines = [
        sample,
        sample.replace("_2", "_2.batch") + "3M",
        sample.replace("_2", "_2.extern") + "8G",
        sample.replace("_2", "_0").replace("research", "other"),
        sample.replace("_2", "_3"),
        sample,
        "incomplete",
    ]
    result = accounting.parse("\n".join(lines), jobs, "cryox-aaaaaaaa", "research")
    assert len(result) == 1
    row = result[0]
    assert row["index"] == 1002 and row["cpu_seconds"] == 86550.5 and row["max_rss"] == 3 * 2**20
    assert row["cpus"] == 6 and row["gpus"] == 2 and row["start"] - row["submit"] == 120
    missing = sample.replace("gres/gpu=2,", "")
    assert accounting.parse(missing, jobs, "cryox-aaaaaaaa", "research")[0]["gpus"] is None
    zero = sample.replace("gres/gpu=2", "gres/gpu=0")
    assert accounting.parse(zero, jobs, "cryox-aaaaaaaa", "research")[0]["gpus"] == 0
    assert accounting.accounting(tmp_path, uid, {})[2] == "accounting_unavailable"
    write_json(path, {**save, "offset": 0})
    with pytest.raises(ValueError, match="identity"):
        accounting.submissions(tmp_path, uid)


def test_agent_shares_status_and_accounting_poll(tmp_path, monkeypatch):
    from cryoxplorer.slurm import status as status_module

    uid = "1" * 32
    agent = Agent(Resources(tmp_path))
    root = tmp_path / "runs" / uid
    entry = {"id": uid, "settings": {"slurm": {}}, "systems": ["C"], "imported": False, "config_hash": "hash"}
    command = ["sbatch", "--job-name=cryox-11111111", str(root / "worker.sbatch"), str(root), "0"]
    write_json(root / "submissions/job.json", dict(job_id="812", sequence=0, indices=[0], offset=0, command=command))
    monkeypatch.setattr(agent, "_run", lambda x: (tmp_path, entry, root, {}))
    monkeypatch.setattr(status_module, "read_run", lambda path: dict(spec={"formulas": ["C"]}, run_id=uid))
    calls = []

    def run(argv):
        calls.append(argv)
        return SimpleNamespace(stdout="812_0|COMPLETED\n" if argv[0] == "sacct" else "")

    monkeypatch.setattr(scheduler, "_run", run)
    for _ in range(3):
        current = agent.handle("status", {"id": uid})
        assert current["status"] == "UNKNOWN" and current["tasks"][0]["reason"] == "awaiting_checkpoint"
        agent.handle("usage", {"id": uid})
    assert [args[0] for args in calls] == ["squeue", "sacct"]
    assert "--format=" + scheduler.ACCOUNTING_FIELDS in calls[-1] and "JobIDRaw" not in str(calls)
    write_json(root / "C/progress.json", dict(status="DONE", attempted=3))
    assert agent.handle("status", {"id": uid})["status"] == "DONE"


def test_slurm_cancel_before_worker_start_expands_the_array(tmp_path, monkeypatch):
    from cryoxplorer.slurm import scheduler
    from cryoxplorer.slurm import status as status_module

    uid = "1" * 32
    write_json(tmp_path / "submissions/zero.json", dict(job_id="812", sequence=0, indices=[0], offset=0))
    monkeypatch.setattr(status_module, "read_run", lambda path: dict(spec={"formulas": ["C"]}, run_id=uid))

    def run(argv):
        if argv[0] == "squeue":
            return SimpleNamespace(stdout="")
        job = "812_0" if "--array" in argv else "812_[0%1]"
        return SimpleNamespace(stdout=f"{job}|CANCELLED by 44\n")

    monkeypatch.setattr(scheduler, "_run", run)
    for cache in (None, {"accounting_user": "researcher"}):
        task = status_module.status(tmp_path, scheduler_cache=cache)["tasks"][0]
        assert task["job_id"] == "812_0"
        assert task["status"] == "STOPPED" and task["reason"] == "scheduler_cancelled"


@pytest.mark.parametrize("state", ["SUSPENDED", "REQUEUED", "REQUEUE_HOLD"])
def test_live_scheduler_state_cannot_be_resumed_during_accounting_timeout(tmp_path, monkeypatch, state):
    from cryoxplorer.slurm import status as status_module

    uid = "1" * 32
    write_json(tmp_path / "submissions/array.json", dict(job_id="812", sequence=0, indices=[0], offset=0))
    monkeypatch.setattr(status_module, "read_run", lambda path: dict(spec={"formulas": ["C"]}, run_id=uid))

    def run(argv):
        if argv[0] == "sacct":
            raise subprocess.TimeoutExpired(argv, 30)
        return SimpleNamespace(stdout=f"812_0|{state}\n812_1|\n")

    monkeypatch.setattr(scheduler, "_run", run)
    observed = status_module.status(tmp_path, scheduler_cache={"accounting_user": "researcher"})
    task = observed["tasks"][0]
    assert task["status"] == "PENDING" and task["scheduler_state"] == state
    assert len(observed["scheduler_errors"]) == 1 and observed["scheduler_errors"][0].startswith("sacct:")
