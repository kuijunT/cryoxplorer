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


@dataclass(frozen=True)
class CpuSlot:
    cpus: tuple[int, ...]
    taskset: str

    def wrap_command(self, command: list[str]) -> list[str]:
        return [self.taskset, "--cpu-list", ",".join(map(str, self.cpus)), *command]

    def apply_environment(self, environment: dict[str, str]) -> None:
        # Global placement lists can refer to CPUs outside this slot.
        environment["OMP_PLACES"] = "threads"
        environment.pop("GOMP_CPU_AFFINITY", None)
        environment.pop("KMP_AFFINITY", None)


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
    import signal
    import subprocess
    import sys
    import threading
    from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
    from contextlib import nullcontext

    from cryoxplorer.identity import execution_ids, identity_field
    from cryoxplorer.progress import ProgressDisplay
    from cryoxplorer.records import cached_progress, read_run, write_json
    from cryoxplorer.relaxation.config import RelaxationConfig

    root = root.expanduser().resolve()
    record = read_run(root)
    if record.get("imported"):
        raise ValueError("Imported runs are read-only")
    config = RelaxationConfig(**record["spec"]["relaxation"])
    # Workers reconcile commits rather than trusting an editable progress cache.
    tasks = list(enumerate(execution_ids(record["spec"])))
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
    if uses_cuda and workers != 1:
        raise ValueError("A local single GPU run requires workers=1")
    pool = None if uses_cuda else LocalCpuSlots(len(tasks), workers, resources["threads"])
    active = set()
    guard = threading.Lock()
    cancelled = threading.Event()
    cancel_deadline = None
    previous = {}
    environment = config.environment(for_relaxation=False)
    for key in ("SLURM_JOB_ID", "SLURM_ARRAY_JOB_ID", "SLURM_ARRAY_TASK_ID"):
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
        with pool.acquire() if pool is not None else nullcontext(None) as slot:
            if cancelled.is_set():
                return {label: formula, "returncode": 130}
            argv = [sys.executable, "-m", "cryoxplorer.worker", str(root), "--index", str(index)]
            if slot is not None:
                argv = slot.wrap_command(argv)
            directory = root / formula
            directory.mkdir(exist_ok=True)
            with (directory / "worker.log").open("a") as log:
                with guard:
                    if cancelled.is_set():
                        return {label: formula, "returncode": 130}
                    process = subprocess.Popen(
                        argv, env=environment, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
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
            return {label: formula, "returncode": returncode}

    if threading.current_thread() is threading.main_thread():
        for signum in (signal.SIGTERM, signal.SIGINT):
            previous[signum] = signal.signal(signum, cancel)
    try:
        if on_ready is not None:
            on_ready()
        with ProgressDisplay(record["spec"], enabled=not no_progress) as display:
            with ThreadPoolExecutor(max_workers=pool.worker_count if pool is not None else 1) as executor:
                futures = {executor.submit(run, task): task[1] for task in tasks}
                pending = set(futures)
                results = {}

                def refresh(final=False):
                    rows = []
                    for _, formula in tasks:
                        row = {**cached_progress(root / formula), label: formula}
                        if (
                            formula in results
                            and results[formula]["returncode"] != 0
                            and row.get("status") not in {"FAILED", "STOPPED"}
                        ):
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
                        results[result[label]] = result
                    refresh(final=not pending)
                results = [results[formula] for _, formula in tasks]
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)
    write_json(root / "local-execution.json", {"workers": workers, "results": results})
    if cancelled.is_set():
        raise KeyboardInterrupt
    return all(row["returncode"] == 0 for row in results)
