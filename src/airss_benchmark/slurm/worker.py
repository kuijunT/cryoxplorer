"""Execute one immutable generation or relaxation task inside a Slurm array."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from airss_benchmark.generation.cli import count_generated_cells, main as generation_main
from airss_benchmark.locking import file_lock
from airss_benchmark.relaxation.config import RelaxationConfig
from airss_benchmark.relaxation.runner import relax_formula_shard
from airss_benchmark.slurm.plan import load_plan, load_relaxation_tasks, load_tasks


def run_worker(
    plan_dir: Path, phase: str, task_index: int, backend: str | None = None, retry_incomplete: bool = False
) -> int:
    """Execute one task selected by its stable array index."""
    plan_dir = plan_dir.expanduser().resolve()
    plan = load_plan(plan_dir)
    identity = plan["identity"]
    if phase == "generation":
        if backend is not None:
            raise ValueError("generation worker 不接受 backend。")
        tasks = load_tasks(plan_dir)
        task = _task_at_index(tasks, task_index)
        formula = task["formula"]
        print(f"task_id={task['task_id']} formula={formula} phase={phase} backend=-")
        return _run_generation(plan_dir, plan["plan_id"], formula, identity, retry_incomplete)
    if phase != "relaxation":
        raise ValueError(f"不支持的阶段：{phase}")
    configs = identity["relaxation_configs"]
    if backend not in configs:
        raise ValueError(f"backend 未在计划中配置：{backend!r}")
    tasks = load_relaxation_tasks(plan_dir, backend)
    task = _task_at_index(tasks, task_index)
    formula = task["formula"]
    print(
        f"task_id={task['task_id']} formula={formula} phase={phase} backend={backend} "
        f"shard={task['shard_index'] + 1}/{task['shard_count']} range={task['start']}:{task['stop']}"
    )
    result = relax_formula_shard(
        formula, Path(identity["structures_root"]), RelaxationConfig(**configs[backend]),
        task["shard_index"], task["shard_count"], task["start"], task["stop"],
        retry_incomplete=retry_incomplete
    )
    if result.success:
        action = "skipped" if result.skipped else "completed"
        print(f"relaxation {action}: outputs={result.output_count}/{result.input_count} run_id={result.run_id}")
        return 0
    print(f"relaxation failed: {result.error}")
    return 1


def _task_at_index(tasks: list[dict], task_index: int) -> dict:
    """Resolve an array index without allowing Python's negative indexing."""
    if task_index < 0 or task_index >= len(tasks):
        raise ValueError(f"array task index 越界：{task_index}，有效范围为 0..{len(tasks) - 1}。")
    return tasks[task_index]


def _run_generation(
    plan_dir: Path, plan_id: str, formula: str, identity: dict, retry_incomplete: bool
) -> int:
    """Build candidates in staging and atomically publish a complete library."""
    structures_root = Path(identity["structures_root"])
    candidate_count = int(identity["candidate_count"])
    lock_path = structures_root / ".locks" / f"generation-{formula}.lock"
    with file_lock(lock_path, blocking=False):
        existing_count = count_generated_cells(formula, structures_root)
        final_dir = structures_root / formula
        if existing_count == candidate_count:
            print(f"{formula}：冻结候选库已完整，跳过 generation。")
            return 0
        if existing_count > candidate_count:
            raise RuntimeError(f"{formula}：冻结候选数超过计划值：{existing_count}/{candidate_count}")
        if final_dir.exists():
            raise RuntimeError(f"{formula}：正式候选目录已存在但不完整，需要人工检查：{final_dir}")

        staging_root = structures_root / ".staging" / plan_id
        staging_root.mkdir(parents=True, exist_ok=True)
        previous = sorted(staging_root.glob(f"{formula}-job-*"))
        if previous and not retry_incomplete:
            raise RuntimeError(f"{formula}：存在未发布 staging 目录，需要显式重试：{previous[0]}")
        if previous:
            _archive_generation_staging(structures_root, plan_id, formula, previous)

        job_token = os.environ.get("SLURM_JOB_ID", f"local-{os.getpid()}")
        if not job_token.replace("-", "").isalnum():
            raise ValueError(f"SLURM_JOB_ID 不能用作 staging 目录名：{job_token!r}")
        attempt_root = staging_root / f"{formula}-job-{job_token}"
        if attempt_root.exists():
            raise FileExistsError(f"generation staging 目录已存在：{attempt_root}")
        returncode = generation_main([
            "--formula", formula, "--count", str(candidate_count), "--seed-cell", identity["seed_cell"]["path"],
            "--output-dir", str(attempt_root)
        ])
        if returncode:
            return returncode
        stage_formula_dir = attempt_root / formula
        staged_count = count_generated_cells(formula, attempt_root)
        if staged_count != candidate_count:
            raise RuntimeError(f"{formula}：staging 候选数与计划不一致：{staged_count}/{candidate_count}")
        if final_dir.exists():
            raise FileExistsError(f"{formula}：发布前发现目标目录已存在：{final_dir}")
        # Readers see either no library or the complete library, never a partial build.
        stage_formula_dir.replace(final_dir)
        attempt_root.rmdir()
        print(f"{formula}：候选库已原子发布，候选数 {staged_count} → {final_dir}")
        return 0


def _archive_generation_staging(
    structures_root: Path, plan_id: str, formula: str, paths: list[Path]
) -> None:
    """Move failed staging attempts aside before an explicit retry."""
    archive_root = structures_root / ".failed" / plan_id / "generation" / formula
    archive_root.mkdir(parents=True, exist_ok=True)
    for path in paths:
        destination = archive_root / path.name
        if destination.exists():
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            destination = archive_root / f"{path.name}-archived-{timestamp}"
        path.replace(destination)
        print(f"{formula}：已归档失败 staging → {destination}")
