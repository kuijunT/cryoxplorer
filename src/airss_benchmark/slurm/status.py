"""Combine filesystem evidence and Slurm records into benchmark task status."""

from __future__ import annotations

import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from airss_benchmark.locking import file_lock
from airss_benchmark.relaxation.config import RelaxationConfig
from airss_benchmark.relaxation.runner import collect_candidate_cells, create_run_id, valid_relaxation_result_ids
from airss_benchmark.slurm.plan import load_plan, load_relaxation_tasks, load_tasks
from airss_benchmark.slurm.scheduler import SchedulerQuery, load_submissions, query_jobs

STATE_SCHEMA_VERSION = 2
OUTPUT_VISIBILITY_GRACE_SECONDS = 30
ACTIVE_STATES = {"PENDING", "RUNNING", "UNKNOWN"}
SLURM_STATE_MAP = {
    "PENDING": "PENDING", "CONFIGURING": "PENDING", "RESV_DEL_HOLD": "PENDING",
    "REQUEUED": "PENDING", "REQUEUE_FED": "PENDING", "RESIZING": "PENDING",
    "RUNNING": "RUNNING", "COMPLETING": "RUNNING", "STAGE_OUT": "RUNNING",
    "PREEMPTED": "RETRYABLE", "NODE_FAIL": "RETRYABLE", "BOOT_FAIL": "RETRYABLE",
    "SPECIAL_EXIT": "RETRYABLE",
    "CANCELLED": "CANCELLED", "DEADLINE": "CANCELLED",
    "COMPLETED": "FAILED", "FAILED": "FAILED", "TIMEOUT": "FAILED", "OUT_OF_MEMORY": "FAILED"
}


def inspect_plan(
    plan_dir: Path, squeue_executable: str = "squeue", sacct_executable: str = "sacct"
) -> dict[str, Any]:
    """Merge local output completeness with recorded Slurm submissions."""
    plan_dir = plan_dir.expanduser().resolve()
    plan = load_plan(plan_dir)
    identity = plan["identity"]
    tasks = load_tasks(plan_dir)
    submissions = load_submissions(plan_dir)
    scheduler = query_jobs((item["job_id"] for item in submissions), squeue_executable, sacct_executable)
    latest = _latest_submissions(submissions)
    previous = _load_previous_results(plan_dir)
    structures_root = Path(identity["structures_root"])
    candidate_count = int(identity["candidate_count"])
    configs = identity["relaxation_configs"]
    relaxation_tasks = {backend: load_relaxation_tasks(plan_dir, backend) for backend in configs}
    tasks_by_formula = {
        backend: {
            formula_index: [item for item in backend_tasks if item["formula_task_index"] == formula_index]
            for formula_index in range(len(tasks))
        }
        for backend, backend_tasks in relaxation_tasks.items()
    }
    task_states = []
    for task in tasks:
        formula = task["formula"]
        generation = _generation_status(structures_root, plan["plan_id"], formula, candidate_count)
        generation = _merge_scheduler(
            generation, latest.get(("generation", None, task["task_index"])), scheduler, task["task_index"],
            previous.get((task["task_index"], "generation", None))
        )
        try:
            formula_inputs = (
                collect_candidate_cells(structures_root / formula) if generation["status"] == "SUCCEEDED" else []
            )
        except OSError:
            formula_inputs = []
        relaxation = {}
        for backend, config in configs.items():
            local = _relaxation_status(structures_root, formula, generation["status"], config)
            shards = []
            for shard_task in tasks_by_formula[backend][task["task_index"]]:
                shard = _relaxation_shard_status(
                    structures_root, formula, generation["status"], config, shard_task, formula_inputs,
                    local.get("run_id")
                )
                shard = _merge_scheduler(
                    shard, latest.get(("relaxation", backend, shard_task["task_index"])), scheduler,
                    shard_task["task_index"],
                    previous.get((shard_task["task_index"], "relaxation-shard", backend))
                )
                shards.append(shard)
            relaxation[backend] = _aggregate_relaxation_status(local, shards)
        task_states.append({
            "task_index": task["task_index"], "task_id": task["task_id"], "formula": formula,
            "generation": generation, "relaxation": relaxation
        })
    state = {
        "schema_version": STATE_SCHEMA_VERSION, "plan_id": plan["plan_id"], "updated_at": _utc_now(),
        "scheduler_errors": list(scheduler.errors), "tasks": task_states
    }
    with file_lock(plan_dir / ".locks" / "state.lock"):
        _write_json(plan_dir / "state.json", state)
    return state


def watch_plan(
    plan_dir: Path, interval: float = 10, squeue_executable: str = "squeue", sacct_executable: str = "sacct",
    max_polls: int | None = None, on_update: Callable[[dict[str, Any]], None] | None = None
) -> dict[str, Any]:
    """Poll a plan until submitted work becomes terminal or the poll limit is reached."""
    if interval <= 0:
        raise ValueError("--interval 必须大于 0。")
    if max_polls is not None and max_polls < 1:
        raise ValueError("--max-polls 必须大于 0。")
    polls = 0
    while True:
        state = inspect_plan(plan_dir, squeue_executable, sacct_executable)
        polls += 1
        if on_update is not None:
            on_update(state)
        submitted_states = _submitted_statuses(state)
        if not submitted_states or not any(status in ACTIVE_STATES for status in submitted_states):
            return state
        if max_polls is not None and polls >= max_polls:
            return state
        time.sleep(interval)


def summarize_state(state: dict[str, Any]) -> dict[str, Counter[str]]:
    """Count formula-level statuses for generation and each relaxation backend."""
    generation = Counter(task["generation"]["status"] for task in state["tasks"])
    backends = sorted({backend for task in state["tasks"] for backend in task["relaxation"]})
    summary = {"generation": generation}
    for backend in backends:
        summary[f"relaxation:{backend}"] = Counter(task["relaxation"][backend]["status"] for task in state["tasks"])
    return summary


def _latest_submissions(submissions: list[dict[str, Any]]) -> dict[tuple[str, str | None, int], dict[str, Any]]:
    """Select the newest submission record for every logical array task."""
    latest = {}
    for submission in sorted(submissions, key=lambda item: item["submitted_at"]):
        for task_index in submission["task_indices"]:
            latest[(submission["phase"], submission.get("backend"), int(task_index))] = submission
    return latest


def _merge_scheduler(
    local: dict[str, Any], submission: dict[str, Any] | None, scheduler: SchedulerQuery, task_index: int,
    previous: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Overlay scheduler state while treating verified local output as authoritative."""
    if submission is None or local["status"] == "SUCCEEDED":
        return local
    result = dict(local)
    array_id = f"{submission['job_id']}_{task_index}"
    slurm_state = scheduler.states.get(array_id) or scheduler.states.get(submission["job_id"])
    result.update({
        "submission_id": submission["submission_id"], "job_id": submission["job_id"],
        "slurm_state": slurm_state, "attempt": submission.get("attempts", {}).get(str(task_index), 1),
        "is_retry": bool(submission.get("is_retry"))
    })
    if slurm_state is None:
        result["status"] = "UNKNOWN"
        result["reason"] = "; ".join(scheduler.errors) or "job is not yet visible in squeue or sacct"
        return result
    if slurm_state == "COMPLETED":
        # A completed job can precede output visibility on network filesystems.
        first_seen = _completed_without_output_at(previous, submission["job_id"])
        result["completed_without_output_at"] = first_seen
        elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(first_seen)).total_seconds()
        if elapsed < OUTPUT_VISIBILITY_GRACE_SECONDS:
            result["status"] = "UNKNOWN"
            result["reason"] = "Slurm completed; waiting for output visibility"
            return result
    if local["status"] == "RETRYABLE" and slurm_state not in {"PENDING", "RUNNING", "CONFIGURING", "COMPLETING"}:
        result["status"] = "RETRYABLE"
        result["reason"] = f"{local['reason']}; previous Slurm state is {slurm_state}"
        return result
    result["status"] = SLURM_STATE_MAP.get(slurm_state, "UNKNOWN")
    result["reason"] = (
        f"Slurm state is {slurm_state}" if slurm_state != "COMPLETED"
        else "Slurm completed but expected output is incomplete"
    )
    return result


def _completed_without_output_at(previous: dict[str, Any] | None, job_id: str) -> str:
    if previous and previous.get("job_id") == job_id and previous.get("slurm_state") == "COMPLETED":
        value = previous.get("completed_without_output_at")
        if isinstance(value, str):
            try:
                datetime.fromisoformat(value)
            except ValueError:
                pass
            else:
                return value
    return _utc_now()


def _load_previous_results(plan_dir: Path) -> dict[tuple[int, str, str | None], dict[str, Any]]:
    """Index the previous snapshot so transient scheduler states remain stable across polls."""
    try:
        state = json.loads((plan_dir / "state.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    results = {}
    for task in state.get("tasks", []):
        task_index = task.get("task_index")
        if not isinstance(task_index, int):
            continue
        if isinstance(task.get("generation"), dict):
            results[(task_index, "generation", None)] = task["generation"]
        for backend, result in task.get("relaxation", {}).items():
            if isinstance(result, dict):
                results[(task_index, "relaxation", backend)] = result
                for shard in result.get("shards", []):
                    shard_task_index = shard.get("task_index")
                    if isinstance(shard_task_index, int):
                        results[(shard_task_index, "relaxation-shard", backend)] = shard
    return results


def _generation_status(structures_root: Path, plan_id: str, formula: str, candidate_count: int) -> dict[str, Any]:
    """Infer generation status from complete, readable output and staging evidence."""
    generation_dir = structures_root / formula / "generation"
    candidates = sorted(
        path for path in generation_dir.glob("*.cell")
        if path.is_file() and path.name.startswith(f"{formula}-") and not path.name.endswith("-orig.cell")
        and path.stat().st_size > 0
    ) if generation_dir.is_dir() else []
    readable = all(_is_readable(path) for path in candidates)
    staging_root = structures_root / ".staging" / plan_id
    has_staging = (staging_root / formula).exists() or any(staging_root.glob(f"{formula}-*"))
    if len(candidates) == candidate_count and readable:
        status, reason = "SUCCEEDED", "candidate library is complete"
    elif has_staging:
        status, reason = "BLOCKED", "staging output requires inspection"
    elif candidates:
        status, reason = "BLOCKED", "candidate library is incomplete"
    else:
        status, reason = "PLANNED", "no candidate output"
    return {"status": status, "candidate_count": len(candidates), "reason": reason}


def _relaxation_status(
    structures_root: Path, formula: str, generation_status: str, config_dict: dict[str, Any]
) -> dict[str, Any]:
    """Evaluate formula-level relaxation completeness from validated RES files."""
    if generation_status != "SUCCEEDED":
        return {"status": "BLOCKED", "reason": "generation is not complete", "run_id": None}
    try:
        input_files = collect_candidate_cells(structures_root / formula)
        config = RelaxationConfig(**config_dict)
        run_id = create_run_id(config, input_files)
    except (OSError, ValueError) as error:
        return {"status": "BLOCKED", "reason": str(error), "run_id": None}
    run_dir = structures_root / formula / "relax" / config.backend / run_id
    if not run_dir.exists():
        return {"status": "PLANNED", "reason": "no relaxation output", "run_id": run_id}
    expected_ids = [path.stem for path in input_files]
    valid_ids = valid_relaxation_result_ids(run_dir, expected_ids)
    summary_path = run_dir / "summary.json"
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        run_status = _read_run_status(run_dir)
        recoverable = bool(valid_ids) or run_status in {"RUNNING", "INTERRUPTED"} or (run_dir / ".working").exists()
        status = "RETRYABLE" if recoverable else "BLOCKED"
        reason = f"interrupted run recoverable from {len(valid_ids)}/{len(expected_ids)} valid results"
        return {"status": status, "reason": reason, "run_id": run_id}
    complete = (
        summary.get("status") == "COMPLETE" and summary.get("input_count") == len(expected_ids)
        and summary.get("output_count") == len(expected_ids)
        and valid_ids == set(expected_ids)
    )
    output_count = len(valid_ids)
    recoverable = summary.get("status") in {"PARTIAL", "INTERRUPTED", "RUNNING"} or output_count > 0
    status = "SUCCEEDED" if complete else "RETRYABLE" if recoverable else "BLOCKED"
    reason = (
        "relaxation output is complete" if complete
        else f"relaxation output is partial: {output_count}/{len(expected_ids)}" if output_count
        else "relaxation output is incomplete"
    )
    return {"status": status, "reason": reason, "run_id": run_id}


def _relaxation_shard_status(
    structures_root: Path, formula: str, generation_status: str, config_dict: dict[str, Any], task: dict[str, Any],
    inputs: list[Path], run_id: str | None
) -> dict[str, Any]:
    """Evaluate one shard, including compatibility with legacy unsharded output."""
    result = {
        "task_index": task["task_index"], "task_id": task["task_id"], "shard_index": task["shard_index"],
        "shard_count": task["shard_count"], "start": task["start"], "stop": task["stop"]
    }
    if generation_status != "SUCCEEDED":
        return {**result, "status": "BLOCKED", "reason": "generation is not complete"}
    if run_id is None or not inputs:
        return {**result, "status": "BLOCKED", "reason": "relaxation run identity is unavailable"}
    config = RelaxationConfig(**config_dict)
    expected = [path.stem for path in inputs[task["start"]:task["stop"]]]
    run_dir = structures_root / formula / "relax" / config.backend / run_id
    shard_dir = run_dir / "shards" / f"{task['shard_index']:04d}"
    valid = valid_relaxation_result_ids(run_dir, expected) | valid_relaxation_result_ids(shard_dir, expected)
    result.update({"run_id": run_id, "input_count": len(expected), "output_count": len(valid)})
    if valid == set(expected):
        return {**result, "status": "SUCCEEDED", "reason": "relaxation shard is complete"}
    if not shard_dir.exists():
        global_status = _read_run_status(run_dir)
        try:
            global_summary_status = json.loads((run_dir / "summary.json").read_text(encoding="utf-8")).get("status")
        except (OSError, json.JSONDecodeError):
            global_summary_status = None
        recoverable = (
            bool(valid) or global_status in {"RUNNING", "INTERRUPTED", "PARTIAL"}
            or global_summary_status in {"RUNNING", "INTERRUPTED", "PARTIAL"} or (run_dir / ".working").exists()
        )
        if recoverable:
            return {**result, "status": "RETRYABLE", "reason": "legacy relaxation output requires shard retry"}
        return {**result, "status": "PLANNED", "reason": "no relaxation shard output"}
    run_status = _read_run_status(shard_dir)
    recoverable = (
        bool(valid) or run_status in {"RUNNING", "INTERRUPTED", "PARTIAL"} or (shard_dir / ".working").exists()
    )
    status = "RETRYABLE" if recoverable else "BLOCKED"
    return {**result, "status": status, "reason": f"relaxation shard is incomplete: {len(valid)}/{len(expected)}"}


def _aggregate_relaxation_status(local: dict[str, Any], shards: list[dict[str, Any]]) -> dict[str, Any]:
    """Reduce shard states to the highest-priority actionable formula state."""
    result = dict(local)
    result["shards"] = shards
    counts = Counter(shard["status"] for shard in shards)
    result["shard_counts"] = dict(counts)
    result["shard_count"] = len(shards)
    if local["status"] == "SUCCEEDED":
        return result
    for status in ("RUNNING", "PENDING", "RETRYABLE", "FAILED", "CANCELLED", "UNKNOWN", "BLOCKED", "PLANNED"):
        if counts[status]:
            result["status"] = status
            break
    output_count = sum(int(shard.get("output_count", 0)) for shard in shards)
    input_count = sum(int(shard.get("input_count", 0)) for shard in shards)
    result["output_count"] = output_count
    result["input_count"] = input_count
    result["reason"] = (
        f"relaxation shards: {counts.get('SUCCEEDED', 0)}/{len(shards)} complete; outputs {output_count}/{input_count}"
    )
    return result


def _read_run_status(run_dir: Path) -> str | None:
    try:
        record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    status = record.get("status")
    return status if isinstance(status, str) else None


def _submitted_statuses(state: dict[str, Any]) -> list[str]:
    statuses = []
    for task in state["tasks"]:
        for result in (task["generation"], *task["relaxation"].values()):
            if result.get("submission_id"):
                statuses.append(result["status"])
    return statuses


def _is_readable(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            handle.read(1)
    except OSError:
        return False
    return True


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
