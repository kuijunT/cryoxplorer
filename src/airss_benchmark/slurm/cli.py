"""Command-line interface for planning, submitting, monitoring, and retrying Slurm jobs."""

from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path

from airss_benchmark.locking import file_lock
from airss_benchmark.slurm.plan import create_plan, load_plan
from airss_benchmark.slurm.scheduler import (
    build_sbatch_command,
    load_submissions,
    retry_count,
    save_submission,
    submit_job,
)
from airss_benchmark.slurm.status import inspect_plan, summarize_state, watch_plan
from airss_benchmark.slurm.templates import write_job_scripts
from airss_benchmark.slurm.worker import run_worker


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Manage CSV-driven AIRSS Slurm job arrays.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    plan_parser = subparsers.add_parser("plan", help="Create an immutable task plan.")
    plan_parser.add_argument("--csv", type=Path, action="append", required=True, dest="csv_paths")
    plan_parser.add_argument("--candidate-count", type=int, required=True)
    plan_parser.add_argument("--seed-cell", type=Path, default=Path("ref_seed.cell"))
    plan_parser.add_argument(
        "--backend", action="append", choices=("torch_sim", "ase", "symmetrix"), dest="backends"
    )
    plan_parser.add_argument("--plan-root", type=Path, default=Path("reports/slurm"))
    plan_parser.add_argument("--structures-root", type=Path, default=Path("data/airss_structures"))
    plan_parser.add_argument("--activate-script", type=Path, help="Environment script sourced by each Slurm task.")
    plan_parser.add_argument(
        "--shard-size", action="append", default=[], metavar="BACKEND=N",
        help="Candidates per shard for one backend; repeat for multiple backends."
    )
    plan_parser.add_argument(
        "--batch-size", action="append", default=[], metavar="BACKEND=N",
        help="Torch-sim structures per vectorized batch."
    )
    plan_parser.add_argument(
        "--process-chunk-size", action="append", default=[], metavar="BACKEND=N",
        help="Structures handled by one short AP process inside each shard."
    )
    plan_parser.add_argument(
        "--omp-threads", action="append", default=[], metavar="BACKEND=N",
        help="OpenMP threads used by one task; repeat for multiple backends."
    )
    plan_parser.add_argument(
        "--pressure-gpa", action="append", default=[], metavar="BACKEND=GPA",
        help="External pressure in GPa for one backend; repeat for multiple backends."
    )

    status_parser = subparsers.add_parser("status", help="Inspect local and Slurm task states.")
    status_parser.add_argument("plan_dir", type=Path)
    _add_query_options(status_parser)

    submit_parser = subparsers.add_parser("submit", help="Submit or preview a Slurm array.")
    _add_submission_options(submit_parser)
    submit_parser.add_argument("--dry-run", action="store_true", help="Print sbatch command without submitting.")

    retry_parser = subparsers.add_parser("retry", help="Resubmit only safely retryable array elements.")
    _add_submission_options(retry_parser)
    retry_parser.add_argument("--max-retries", type=int, default=2)
    retry_parser.add_argument("--dry-run", action="store_true", help="Print retry sbatch command without submitting.")

    watch_parser = subparsers.add_parser("watch", help="Poll Slurm and output completeness until jobs finish.")
    watch_parser.add_argument("plan_dir", type=Path)
    watch_parser.add_argument("--interval", type=float, default=10)
    watch_parser.add_argument("--max-polls", type=int, help="Stop after N polls; mainly useful for diagnostics.")
    _add_query_options(watch_parser)

    worker_parser = subparsers.add_parser("worker", help="Execute one array task; intended for generated scripts.")
    worker_parser.add_argument("plan_dir", type=Path)
    worker_parser.add_argument("--phase", choices=("generation", "relaxation"), required=True)
    worker_parser.add_argument("--backend", choices=("torch_sim", "ase", "symmetrix"))
    worker_parser.add_argument("--index", type=int, required=True)
    worker_parser.add_argument("--retry-incomplete", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.command == "plan":
            plan_dir = create_plan(
                args.csv_paths, args.candidate_count, args.seed_cell, args.backends or ("torch_sim",),
                args.plan_root, args.structures_root, args.activate_script,
                _parse_backend_values(args.shard_size, "--shard-size"),
                _parse_backend_values(args.batch_size, "--batch-size"),
                _parse_backend_values(args.omp_threads, "--omp-threads"),
                _parse_backend_floats(args.pressure_gpa, "--pressure-gpa"),
                _parse_backend_values(args.process_chunk_size, "--process-chunk-size")
            )
            plan = load_plan(plan_dir)
            print(f"计划已就绪：{plan['plan_id']}，任务数 {len(plan['identity']['tasks'])} → {plan_dir}")
        elif args.command == "status":
            state = inspect_plan(args.plan_dir, args.squeue_executable, args.sacct_executable)
            print_state(state)
        elif args.command in {"submit", "retry"}:
            is_retry = args.command == "retry"
            with file_lock(args.plan_dir.resolve() / ".locks" / "submission.lock", blocking=False):
                plan = load_plan(args.plan_dir)
                if args.all_backends:
                    if args.phase != "relaxation" or args.backend is not None:
                        raise ValueError("--all-backends 仅能用于 relaxation，且不能同时指定 --backend。")
                    backends = sorted(plan["identity"]["relaxation_configs"])
                else:
                    backends = [args.backend]
                concurrency_overrides = _parse_backend_values(args.backend_concurrency, "--backend-concurrency")
                if args.phase == "generation" and (args.backend is not None or concurrency_overrides):
                    raise ValueError("generation 不接受 --backend 或 --backend-concurrency。")
                configured_backends = set(plan["identity"]["relaxation_configs"])
                requested_backends = configured_backends if args.all_backends else {item for item in backends if item}
                unknown_concurrency = set(concurrency_overrides) - requested_backends
                if unknown_concurrency:
                    raise ValueError(
                        f"--backend-concurrency 包含本次未提交的 backend：{', '.join(sorted(unknown_concurrency))}"
                    )
                submitted = 0
                for requested_backend in backends:
                    prepared_batches = _prepare_submissions(args, is_retry, requested_backend)
                    if not prepared_batches:
                        continue
                    for command, indices, backend, submission_is_retry in prepared_batches:
                        if args.dry_run:
                            print(shlex.join(command))
                        else:
                            job_id = submit_job(command)
                            snapshot = save_submission(
                                args.plan_dir, args.phase, backend, job_id, indices, command,
                                is_retry=submission_is_retry
                            )
                            action = "重试已提交" if submission_is_retry else "作业已提交"
                            print(f"Slurm {action}：job_id={job_id}，tasks={len(indices)}，快照={snapshot}")
                        submitted += 1
                if not submitted:
                    message = "没有可安全重试的任务。" if is_retry else "没有符合条件的待提交任务。"
                    print(message)
        elif args.command == "watch":
            watch_plan(
                args.plan_dir, args.interval, args.squeue_executable, args.sacct_executable,
                args.max_polls, print_state
            )
        elif args.command == "worker":
            return run_worker(args.plan_dir, args.phase, args.index, args.backend, args.retry_incomplete)
    except KeyboardInterrupt:
        print("\n已退出监控；未取消任何 Slurm 作业。", file=sys.stderr)
        return 130
    except (OSError, RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


def _prepare_submissions(
    args: argparse.Namespace, is_retry: bool = False, requested_backend: str | None = None
) -> list[tuple[list[str], list[int], str | None, bool]]:
    plan = load_plan(args.plan_dir)
    write_job_scripts(args.plan_dir)
    state = inspect_plan(args.plan_dir, args.squeue_executable, args.sacct_executable)
    backend = requested_backend
    if args.phase == "relaxation":
        configured = sorted(plan["identity"]["relaxation_configs"])
        if backend is None and len(configured) == 1:
            backend = configured[0]
        if backend not in configured:
            raise ValueError(f"backend 未在计划中配置：{backend!r}；可用值：{', '.join(configured)}")
    if is_retry and args.max_retries < 0:
        raise ValueError("--max-retries 不能小于 0。")
    submissions = load_submissions(args.plan_dir)
    indices = []
    contains_retry = False
    task_states = []
    for task in state["tasks"]:
        if args.phase == "generation":
            task_states.append((task["task_index"], task["generation"]))
        else:
            task_states.extend((shard["task_index"], shard) for shard in task["relaxation"][backend]["shards"])
    for task_index, task_state in task_states:
        status = task_state["status"]
        if status not in ({"RETRYABLE"} if is_retry else {"PLANNED", "RETRYABLE"}):
            continue
        retries = retry_count(submissions, args.phase, backend, task_index)
        max_retries = args.max_retries if is_retry else 2
        if status == "RETRYABLE" and retries >= max_retries:
            continue
        indices.append(task_index)
        contains_retry = contains_retry or status == "RETRYABLE"
    submission_is_retry = is_retry or contains_retry
    if not indices:
        return []
    concurrency = _parse_backend_values(
        args.backend_concurrency, "--backend-concurrency"
    ).get(backend, args.array_concurrency)
    if args.array_batch_size < 1:
        raise ValueError("--array-batch-size 必须大于 0。")
    if args.max_array_submissions is not None and args.max_array_submissions < 1:
        raise ValueError("--max-array-submissions 必须大于 0。")
    array_batches = _array_batches(indices, args.array_batch_size)
    if args.max_array_submissions is not None:
        array_batches = array_batches[:args.max_array_submissions]
    batch_concurrency = max(1, concurrency // len(array_batches))
    prepared = []
    for task_offset, batch_indices in array_batches:
        command = build_sbatch_command(
            args.plan_dir, args.phase, batch_indices, backend, batch_concurrency, args.partition, args.account,
            args.qos, args.time_limit, args.cpus_per_task, args.memory, args.gres, args.exclude,
            args.sbatch_executable, retry=submission_is_retry, task_offset=task_offset
        )
        prepared.append((command, batch_indices, backend, submission_is_retry))
    return prepared


def _array_batches(indices: list[int], max_array_size: int = 1001) -> list[tuple[int, list[int]]]:
    """Group global task indices into Slurm arrays whose local IDs fit MaxArraySize."""
    if max_array_size < 1:
        raise ValueError("max_array_size 必须大于 0。")
    batches: dict[int, list[int]] = {}
    for index in sorted(set(indices)):
        offset = index // max_array_size * max_array_size
        batches.setdefault(offset, []).append(index)
    return sorted(batches.items())


def print_state(state: dict) -> None:
    print(f"计划 {state['plan_id']} 状态（{state['updated_at']}）")
    for scope, counts in summarize_state(state).items():
        details = ", ".join(f"{status}={count}" for status, count in sorted(counts.items()))
        print(f"{scope}: {details}")
    for error in state.get("scheduler_errors", []):
        print(f"scheduler warning: {error}")
    for task in state["tasks"]:
        results = [("generation", task["generation"])]
        results.extend((f"relaxation:{backend}", result) for backend, result in task["relaxation"].items())
        for scope, result in results:
            if result["status"] in {"BLOCKED", "FAILED", "RETRYABLE", "CANCELLED", "UNKNOWN"}:
                job = f" job={result['job_id']}" if result.get("job_id") else ""
                print(f"{result['status']} {task['task_index']} {task['formula']} {scope}:{job} {result['reason']}")


def _add_query_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--squeue-executable", default="squeue")
    parser.add_argument("--sacct-executable", default="sacct")


def _add_submission_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("plan_dir", type=Path)
    parser.add_argument("--phase", choices=("generation", "relaxation"), required=True)
    parser.add_argument("--backend", choices=("torch_sim", "ase", "symmetrix"))
    parser.add_argument("--all-backends", action="store_true", help="Submit every configured relaxation backend.")
    parser.add_argument("--array-concurrency", type=int, default=20)
    parser.add_argument(
        "--array-batch-size", type=int, default=1001,
        help="Maximum number of local array IDs in one submission."
    )
    parser.add_argument(
        "--max-array-submissions", type=int,
        help="Submit at most this many array batches in one invocation."
    )
    parser.add_argument(
        "--backend-concurrency", action="append", default=[], metavar="BACKEND=N",
        help="Per-backend array throttle used with --all-backends."
    )
    parser.add_argument("--partition")
    parser.add_argument("--account")
    parser.add_argument("--qos")
    parser.add_argument("--time", dest="time_limit")
    parser.add_argument("--cpus-per-task", type=int)
    parser.add_argument("--mem", dest="memory")
    parser.add_argument("--gres")
    parser.add_argument("--exclude", help="Comma-separated Slurm nodes to exclude from this submission.")
    parser.add_argument("--sbatch-executable", default="sbatch")
    _add_query_options(parser)


def _parse_backend_values(values: list[str], option: str) -> dict[str, int]:
    parsed = {}
    valid_backends = {"torch_sim", "ase", "symmetrix"}
    for value in values:
        backend, separator, number = value.partition("=")
        if not separator or backend not in valid_backends:
            raise ValueError(f"{option} 格式必须为 BACKEND=N：{value!r}")
        try:
            parsed_value = int(number)
        except ValueError as error:
            raise ValueError(f"{option} 必须使用整数：{value!r}") from error
        if parsed_value < 1:
            raise ValueError(f"{option} 必须大于 0：{value!r}")
        if backend in parsed:
            raise ValueError(f"{option} 重复指定 backend：{backend}")
        parsed[backend] = parsed_value
    return parsed


def _parse_backend_floats(values: list[str], option: str) -> dict[str, float]:
    parsed = {}
    valid_backends = {"torch_sim", "ase", "symmetrix"}
    for value in values:
        backend, separator, number = value.partition("=")
        if not separator or backend not in valid_backends:
            raise ValueError(f"{option} 格式必须为 BACKEND=VALUE：{value!r}")
        try:
            parsed_value = float(number)
        except ValueError as error:
            raise ValueError(f"{option} 必须使用数字：{value!r}") from error
        if parsed_value < 0:
            raise ValueError(f"{option} 不能小于 0：{value!r}")
        if backend in parsed:
            raise ValueError(f"{option} 重复指定 backend：{backend}")
        parsed[backend] = parsed_value
    return parsed


if __name__ == "__main__":
    raise SystemExit(main())
