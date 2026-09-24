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


def build_sbatch_command(
    plan_dir: Path, phase: str, task_indices: list[int], backend: str | None = None, array_concurrency: int = 20,
    partition: str | None = None, account: str | None = None, qos: str | None = None,
    time_limit: str | None = None, cpus_per_task: int | None = None, memory: str | None = None,
    gres: str | None = None, exclude: str | None = None, sbatch_executable: str = "sbatch", retry: bool = False,
    task_offset: int = 0
) -> list[str]:
    """Build a Slurm array submission command."""
    if phase not in {"generation", "relaxation"}:
        raise ValueError(f"不支持的阶段：{phase}")
    if phase == "relaxation" and not backend:
        raise ValueError("relaxation 阶段必须指定 backend。")
    if not task_indices:
        raise ValueError("没有可提交的任务。")
    if array_concurrency < 1:
        raise ValueError("--array-concurrency 必须大于 0。")
    if cpus_per_task is not None and cpus_per_task < 1:
        raise ValueError("--cpus-per-task 必须大于 0。")
    if task_offset < 0 or any(index < task_offset for index in task_indices):
        raise ValueError("task_offset 必须是不大于所有任务索引的非负整数。")
    plan_dir = plan_dir.expanduser().resolve()
    label = "generation" if phase == "generation" else f"relaxation-{backend}"
    array = _format_array_indices(index - task_offset for index in task_indices) + f"%{array_concurrency}"
    command = [
        sbatch_executable, "--parsable", f"--array={array}", f"--job-name=cryox-{label}-{plan_dir.name[:8]}",
        f"--output={plan_dir / 'logs' / f'{label}-%A_%a.out'}"
    ]
    options = {
        "partition": partition, "account": account, "qos": qos, "time": time_limit,
        "cpus-per-task": cpus_per_task, "mem": memory, "gres": gres, "exclude": exclude
    }
    command.extend(f"--{name}={value}" for name, value in options.items() if value is not None)
    command.extend([str(plan_dir / "scripts" / f"{label}.sbatch"), str(plan_dir), str(task_offset)])
    if retry:
        command.append("retry")
    return command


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


def save_submission(
    plan_dir: Path, phase: str, backend: str | None, job_id: str, task_indices: list[int], command: list[str],
    is_retry: bool = False
) -> Path:
    """Persist an immutable submission record with per-task attempt numbers."""
    timestamp = datetime.now(timezone.utc)
    label = phase if backend is None else f"{phase}-{backend}"
    submission_id = f"{label}-{job_id}-{timestamp.strftime('%Y%m%dT%H%M%S%fZ')}"
    prior = load_submissions(plan_dir)
    attempts = {
        str(index): 1 + sum(
            index in item["task_indices"] and item["phase"] == phase and item.get("backend") == backend
            for item in prior
        )
        for index in sorted(set(task_indices))
    }
    payload = {
        "schema_version": 1, "submission_id": submission_id, "plan_id": plan_dir.resolve().name,
        "phase": phase, "backend": backend, "job_id": job_id, "task_indices": sorted(set(task_indices)),
        "attempts": attempts, "is_retry": is_retry, "command": command, "submitted_at": timestamp.isoformat()
    }
    path = plan_dir.resolve() / "submissions" / f"{submission_id}.json"
    _write_json(path, payload)
    return path


def load_submissions(plan_dir: Path) -> list[dict[str, Any]]:
    """Load and validate all submission snapshots for a plan."""
    plan_dir = plan_dir.expanduser().resolve()
    submissions_dir = plan_dir / "submissions"
    submissions = []
    paths = sorted(submissions_dir.glob("*.json")) if submissions_dir.is_dir() else []
    for path in paths:
        try:
            submission = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"submission 快照无效：{path}: {error}") from error
        valid_indices = (
            isinstance(submission.get("task_indices"), list)
            and all(isinstance(index, int) and index >= 0 for index in submission["task_indices"])
        )
        valid_scope = (
            submission.get("phase") in {"generation", "relaxation"}
            and (submission.get("phase") == "relaxation") == bool(submission.get("backend"))
        )
        if (
            submission.get("schema_version") != 1 or submission.get("plan_id") != plan_dir.name
            or not str(submission.get("job_id", "")).isdigit() or not valid_indices or not valid_scope
            or not isinstance(submission.get("submitted_at"), str)
        ):
            raise ValueError(f"submission 快照格式无效：{path}")
        submission.setdefault("attempts", {str(index): 1 for index in submission["task_indices"]})
        submission.setdefault("is_retry", False)
        submissions.append(submission)
    return submissions


def retry_count(
    submissions: list[dict[str, Any]], phase: str, backend: str | None, task_index: int
) -> int:
    return sum(
        bool(item.get("is_retry")) and item["phase"] == phase and item.get("backend") == backend
        and task_index in item["task_indices"]
        for item in submissions
    )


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
