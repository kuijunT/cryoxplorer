"""Submit Slurm arrays and reconcile scheduler state from squeue and sacct."""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass

ACCOUNTING_FIELDS = "JobID,State,JobName,User,ElapsedRaw,TotalCPU,AllocTRES,Submit,Start,End,NodeList,Suspended,MaxRSS"


@dataclass(frozen=True)
class SchedulerQuery:
    states: dict[str, str]
    errors: tuple[str, ...] = ()
    accounting: str | None = None


def _format_array_indices(task_indices: Iterable[int]) -> str:
    """Compress sorted task indices into Slurm's range syntax."""
    indices = sorted(set(task_indices))
    ranges = []
    start = previous = indices[0]
    for index in indices[1:]:
        if index == previous + 1:
            previous = index
            continue
        ranges.append(str(start) if start == previous else f"{start}-{previous}")
        start = previous = index
    ranges.append(str(start) if start == previous else f"{start}-{previous}")
    return ",".join(ranges)


def submit_job(command: list[str]) -> str:
    """Submit an array and return the numeric job ID emitted by sbatch."""
    completed = _run(command)
    job_id = completed.stdout.strip().split(";", maxsplit=1)[0]
    if not re.fullmatch(r"[0-9]+", job_id):
        raise RuntimeError(f"sbatch 返回了无效 job ID：{completed.stdout.strip()!r}")
    return job_id


def query_jobs(
    job_ids: Iterable[str],
    squeue_executable: str = "squeue",
    sacct_executable: str = "sacct",
    *,
    accounting_user: str | None = None,
) -> SchedulerQuery:
    """Combine live squeue state with sacct history, preferring live records."""
    unique_ids = sorted(set(job_ids), key=int)
    if not unique_ids:
        return SchedulerQuery({})
    states: dict[str, str] = {}
    errors = []
    accounting = None
    job_argument = ",".join(unique_ids)
    try:
        squeue = _run([squeue_executable, "--noheader", "--array", "--format=%i|%T", f"--jobs={job_argument}"])
        states.update(_parse_state_lines(squeue.stdout))
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        errors.append(f"squeue: {error}")
    try:
        # JobID retains parent_index. Without --array, a cancellation before
        # dispatch can be returned as "123_[0-9%2]" even for a single task.
        fields = ACCOUNTING_FIELDS if accounting_user else "JobID,State"
        args = [
            sacct_executable,
            "--array",
            "--noheader",
            "--parsable2",
            f"--format={fields}",
            f"--jobs={job_argument}",
        ]
        if accounting_user:
            args.append(f"--user={accounting_user}")
        sacct = _run(args)
        if accounting_user:
            accounting = sacct.stdout
        accounting_states = _parse_state_lines(sacct.stdout)
        # squeue is fresher for active jobs; sacct fills in tasks that already left the queue.
        states = {**accounting_states, **states}
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        errors.append(f"sacct: {error}")
    return SchedulerQuery(states, tuple(errors), accounting)


def _parse_state_lines(output: str) -> dict[str, str]:
    """Normalize Slurm's array IDs and decorated state names."""
    states = {}
    for line in output.splitlines():
        fields = line.strip().split("|", maxsplit=2)
        if len(fields) < 2:
            continue
        job_id, state = fields[0].strip(), fields[1].strip().upper()
        if not state or not re.fullmatch(r"[0-9]+(?:_[0-9]+)?", job_id):
            continue
        states[job_id] = state.split(maxsplit=1)[0].rstrip("+")
    return states


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    executable = shutil.which(command[0])
    if executable is None:
        raise FileNotFoundError(f"找不到命令：{command[0]}")
    completed = subprocess.run([executable, *command[1:]], text=True, capture_output=True, check=False, timeout=30)
    if completed.returncode:
        detail = completed.stderr.strip() or completed.stdout.strip() or f"exit code {completed.returncode}"
        raise RuntimeError(f"{command[0]} 执行失败：{detail}")
    return completed
