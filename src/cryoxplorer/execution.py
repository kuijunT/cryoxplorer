"""Allocate disjoint CPU slots for local formula-level AP processes."""

from __future__ import annotations

import os
import shutil
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from queue import Queue
from threading import Condition


@dataclass(frozen=True)
class CpuSlot:
    cpus: tuple[int, ...]
    taskset: str
    device: str | None = None

    def wrap_command(self, command: list[str]) -> list[str]:
        return [self.taskset, "--cpu-list", ",".join(map(str, self.cpus)), *command]

    def apply_environment(self, environment: dict[str, str]) -> None:
        # Global placement lists can refer to CPUs outside this slot.
        environment["OMP_PLACES"] = "threads"
        environment.pop("GOMP_CPU_AFFINITY", None)
        environment.pop("KMP_AFFINITY", None)
        if self.device is not None:
            environment["CUDA_VISIBLE_DEVICES"] = self.device


class ResourcePool:
    """Lease a variable number of CPUs and at most one visible GPU per worker."""

    def __init__(self, cpu: int, devices: list[str], count: int):
        taskset = shutil.which("taskset")
        if not taskset:
            raise RuntimeError("Automatic allocation requires taskset (util-linux)")
        self.taskset = taskset
        self.cpus = sorted(os.sched_getaffinity(0))[:cpu]
        if len(self.cpus) != cpu or cpu < 1 or count < 1 or len(set(devices)) != len(devices):
            raise ValueError("Invalid or unavailable CPU/GPU allocation")
        self.capacity = cpu
        self.devices = list(devices)
        self.gpu = bool(devices)
        self.worker_count = min(count, len(devices) or cpu)
        self.ready = Condition()

    @contextmanager
    def acquire(self, width: int) -> Iterator[CpuSlot]:
        """Reserve both resources atomically, including cleanup on exceptions."""
        if not 1 <= width <= self.capacity:
            raise ValueError("Thread count exceeds CPU budget")
        with self.ready:
            self.ready.wait_for(lambda: width <= len(self.cpus) and (not self.gpu or bool(self.devices)))
            devices = self.devices[:1]
            cpus = self.cpus[:width]
            del self.devices[:1]
            del self.cpus[:width]
        try:
            yield CpuSlot(tuple(cpus), self.taskset, devices[0] if devices else None)
        finally:
            with self.ready:
                self.cpus.extend(cpus)
                self.devices.extend(devices)
                self.ready.notify_all()


def _automatic_pool(plan: dict) -> ResourcePool:
    from cryoxplorer.optimization.planning import local_limits, visible_devices

    if plan["slurm"]:
        raise ValueError("A Slurm run must be resumed with Slurm")
    visible, memory = local_limits()
    if plan["cpu_budget"] > visible:
        raise ValueError("CPU budget exceeds the current allocation")
    slots = 1 if memory is None else int(memory * 0.85 // plan["memory_per_worker"])
    count = plan["gpu_budget"]
    devices = visible_devices()[:count] if count else []
    if len(devices) < count:
        raise ValueError("Insufficient visible GPUs for this run")
    return ResourcePool(plan["cpu_budget"], devices, min(plan["concurrent"], slots))


class LocalCpuSlots:
    """Lease fixed CPU sets, returning each slot even when its task raises."""

    def __init__(self, task_count: int, max_workers: int, threads: int, auto_threads: bool = False):
        if any(
            isinstance(value, bool) or not isinstance(value, int) or value < 1
            for value in (task_count, max_workers, threads)
        ):
            raise ValueError("任务数、并发数和线程数必须大于 0。")
        if not hasattr(os, "sched_getaffinity"):
            raise RuntimeError("本地 CPU 分配需要支持 sched_getaffinity 的 Linux 环境。")
        cpus = sorted(os.sched_getaffinity(0))
        if threads > len(cpus):
            raise ValueError(f"每任务需要 {threads} 个 CPU，但当前仅允许使用 {len(cpus)} 个。")
        taskset = shutil.which("taskset")
        if taskset is None:
            raise RuntimeError("本地 CPU 分配需要 taskset（util-linux），请先安装。")
        self.worker_count = min(task_count, max_workers, len(cpus) // threads)
        self.threads = len(cpus) // self.worker_count if auto_threads else threads
        self.slots = tuple(
            CpuSlot(tuple(cpus[index * self.threads : (index + 1) * self.threads]), taskset)
            for index in range(self.worker_count)
        )
        self._available: Queue[CpuSlot] = Queue()
        for slot in self.slots:
            self._available.put(slot)

    @contextmanager
    def acquire(self) -> Iterator[CpuSlot]:
        slot = self._available.get()
        try:
            yield slot
        finally:
            self._available.put(slot)


def execute_local(
    root: Path,
    workers: int = 1,
    *,
    no_progress: bool = False,
    on_ready: Callable[[], None] | None = None,
    stop_requested: Callable[[], bool] | None = None,
) -> bool:
    """Launch bounded workers. Notify a supervisor only after cancellation handlers are active."""
    from contextlib import nullcontext

    from cryoxplorer.locking import file_lock
    from cryoxplorer.paths import contains_symlink
    from cryoxplorer.records import read_run

    root = root.expanduser().resolve()
    record = read_run(root)
    lock = root / ".locks" / "automatic-manager.lock"
    automatic = "optimization" in record["spec"]
    if automatic and contains_symlink(lock):
        raise ValueError("Unsafe manager lock")
    with file_lock(lock, blocking=False) if automatic else nullcontext():
        return _launch_local(root, record, workers, no_progress, on_ready, stop_requested)


def _launch_local(root, record, workers, no_progress, on_ready, stop_requested):
    """Keep a single lease pool for the entire automatic experiment, including resumes."""
    import signal
    import subprocess
    import sys
    import threading
    from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
    from contextlib import nullcontext

    from cryoxplorer.identity import execution_ids, identity_field
    from cryoxplorer.optimization.planning import units_for
    from cryoxplorer.paths import contains_symlink
    from cryoxplorer.progress import ProgressDisplay
    from cryoxplorer.records import cached_progress, write_json
    from cryoxplorer.relaxation.config import RelaxationConfig

    if record.get("imported"):
        raise ValueError("Imported runs are read-only")
    config = RelaxationConfig(**record["spec"]["relaxation"])
    # Workers reconcile commits rather than trusting an editable progress cache.
    formulas = execution_ids(record["spec"])
    plan = record["spec"].get("optimization")
    units = units_for(record["spec"])
    tasks = [(i, formulas[unit["system"]]) for i, unit in enumerate(units)]
    label = identity_field(record["spec"])
    if workers < 1:
        raise ValueError("workers must be positive")
    if not tasks:
        return True
    from cryoxplorer.generation.runtime import resource_requirements

    resources = resource_requirements(record["spec"])
    uses_cuda = resources["uses_cuda"]
    if resources["threads"] > len(os.sched_getaffinity(0)):
        raise ValueError("Generator/relaxation thread budget exceeds available logical CPUs")
    if plan:
        pool = _automatic_pool(plan)
        workers = pool.worker_count
    elif uses_cuda and workers != 1:
        raise ValueError("A local single GPU run requires workers=1")
    else:
        pool = None if uses_cuda else LocalCpuSlots(len(tasks), workers, resources["threads"])
    active = set()
    guard = threading.Lock()
    cancelled = threading.Event()
    cancel_deadline = None
    previous = {}
    environment = config.environment(for_relaxation=False)
    for key in ("SLURM_JOB_ID", "SLURM_ARRAY_JOB_ID", "SLURM_ARRAY_TASK_ID", "SLURM_JOB_END_TIME"):
        environment.pop(key, None)

    def cancel(*_):
        nonlocal cancel_deadline
        if cancel_deadline is None:
            cancel_deadline = time.monotonic() + 15
        cancelled.set()
        with guard:
            for process in active:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass

    def run(task):
        index, formula = task
        unit = units[index]
        if isinstance(pool, ResourcePool):
            lease = pool.acquire(max(unit["threads"], unit.get("startup_threads", 1)))
        else:
            lease = pool.acquire() if pool is not None else nullcontext(None)
        with lease as slot:
            if cancelled.is_set():
                return {label: formula, "returncode": 130}
            argv = [sys.executable, "-m", "cryoxplorer.worker", str(root), "--index", str(index)]
            env = environment.copy()
            if slot is not None:
                argv = slot.wrap_command(argv)
                slot.apply_environment(env)
            directory = root / formula
            log_file = directory / (f"worker-{unit['part']}.log" if unit.get("part") else "worker.log")
            if contains_symlink(log_file):
                raise ValueError("Unsafe worker log path")
            directory.mkdir(exist_ok=True)
            with log_file.open("a") as log:
                with guard:
                    if cancelled.is_set():
                        return {label: formula, "returncode": 130}
                    process = subprocess.Popen(
                        argv, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
                    )
                    active.add(process)
                try:
                    while process.poll() is None:
                        try:
                            timeout = 1 if cancel_deadline is None else max(0, cancel_deadline - time.monotonic())
                            process.wait(timeout=timeout)
                        except subprocess.TimeoutExpired:
                            # A one-second wait may have started before cancellation.
                            if cancel_deadline is not None and time.monotonic() >= cancel_deadline:
                                os.killpg(process.pid, signal.SIGKILL)
                    returncode = process.wait()
                finally:
                    with guard:
                        active.discard(process)
            if no_progress:
                print(f"{formula}: exit={returncode}; progress={directory / 'progress.json'}", flush=True)
            result = {label: formula, "returncode": returncode}
            if plan:
                result.update(index=index, part=unit["part"])
            return result

    if threading.current_thread() is threading.main_thread():
        for signum in (signal.SIGTERM, signal.SIGINT):
            previous[signum] = signal.signal(signum, cancel)
    try:
        if on_ready is not None:
            on_ready()
        with ProgressDisplay(record["spec"], enabled=not no_progress) as display:
            with ThreadPoolExecutor(max_workers=pool.worker_count if pool is not None else 1) as executor:
                futures = {executor.submit(run, task): task[0] for task in tasks}
                pending = set(futures)
                results = {}

                def refresh(final=False):
                    rows = []
                    failed = {r[label] for r in results.values() if r["returncode"] != 0}
                    for formula in formulas:
                        row = {**cached_progress(root / formula), label: formula}
                        if formula in failed and row.get("status") not in {"FAILED", "STOPPED"}:
                            row["status"] = "STOPPED" if cancelled.is_set() else "FAILED"
                        rows.append(row)
                    display.update(rows, final=final)

                refresh()
                while pending:
                    if stop_requested is not None and not cancelled.is_set() and stop_requested():
                        cancel()
                    completed, pending = wait(pending, timeout=1, return_when=FIRST_COMPLETED)
                    for future in completed:
                        result = future.result()
                        results[futures[future]] = result
                    refresh(final=not pending)
                ordered = [results[i] for i, _ in tasks]
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)
    write_json(root / "local-execution.json", {"workers": workers, "results": ordered})
    if cancelled.is_set():
        raise KeyboardInterrupt
    return all(row["returncode"] == 0 for row in ordered)
