"""Submit Slurm arrays and reconcile scheduler state from squeue and sacct."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


@dataclass(frozen=True)
class SchedulerQuery:
    states: dict[str, str]
    errors: tuple[str, ...] = ()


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
    job_ids: Iterable[str], squeue_executable: str = "squeue", sacct_executable: str = "sacct"
) -> SchedulerQuery:
    """Combine live squeue state with sacct history, preferring live records."""
    unique_ids = sorted(set(job_ids), key=int)
    if not unique_ids:
        return SchedulerQuery({})
    states: dict[str, str] = {}
    errors = []
    job_argument = ",".join(unique_ids)
    try:
        squeue = _run([
            squeue_executable, "--noheader", "--array", "--format=%i|%T", f"--jobs={job_argument}"
        ])
        states.update(_parse_state_lines(squeue.stdout))
    except (OSError, RuntimeError) as error:
        errors.append(f"squeue: {error}")
    try:
        sacct = _run([
            sacct_executable, "--noheader", "--parsable2", "--format=JobIDRaw,State", f"--jobs={job_argument}"
        ])
        accounting_states = _parse_state_lines(sacct.stdout)
        # squeue is fresher for active jobs; sacct fills in tasks that already left the queue.
        states = {**accounting_states, **states}
    except (OSError, RuntimeError) as error:
        errors.append(f"sacct: {error}")
    return SchedulerQuery(states, tuple(errors))


def _parse_state_lines(output: str) -> dict[str, str]:
    """Normalize Slurm's array IDs and decorated state names."""
    states = {}
    for line in output.splitlines():
        fields = line.strip().split("|", maxsplit=2)
        if len(fields) < 2:
            continue
        job_id, state = fields[0].strip(), fields[1].strip().upper()
        if "." in job_id or not re.fullmatch(r"[0-9]+(?:_[0-9]+)?", job_id):
            continue
        states[job_id] = state.split(maxsplit=1)[0].rstrip("+")
    return states


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    executable = shutil.which(command[0])
    if executable is None:
        raise FileNotFoundError(f"找不到命令：{command[0]}")
    completed = subprocess.run(
        [executable, *command[1:]], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        check=False, timeout=30
    )
    if completed.returncode:
        detail = completed.stderr.strip() or completed.stdout.strip() or f"exit code {completed.returncode}"
        raise RuntimeError(f"{command[0]} 执行失败：{detail}")
    return completed


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)
