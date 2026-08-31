from __future__ import annotations

import hashlib
import json
import os
import platform
import resource
import signal
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Iterable

from airss_benchmark.locking import file_lock
from airss_benchmark.relaxation.config import RelaxationConfig

_METRIC_KEYS = (
    "average_seconds_per_structure", "cpu_seconds", "cumulative_cpu_seconds", "cpu_core_hours",
    "allocated_cpus", "cpu_efficiency_percent", "peak_rss_mb", "batch_size", "omp_num_threads",
    "mkl_num_threads", "success_rate", "retry_count", "optimization_step_count", "average_optimization_steps",
    "min_optimization_steps", "max_optimization_steps", "convergence_record_count", "converged_count",
    "convergence_rate"
)


@dataclass(frozen=True)
class RelaxationResult:
    formula: str
    backend: str
    run_id: str
    run_dir: Path
    input_count: int
    output_count: int
    returncode: int
    success: bool
    skipped: bool = False
    error: str = ""


def _allocated_cpus(config: RelaxationConfig) -> int:
    value = os.environ.get("SLURM_CPUS_PER_TASK")
    try:
        return max(1, int(value)) if value is not None else max(1, config.omp_num_threads or 1)
    except ValueError:
        return max(1, config.omp_num_threads or 1)


def _relaxation_metrics(run_dir: Path, candidate_ids: Iterable[str]) -> dict[str, int | float | None]:
    steps = []
    convergence = []
    for candidate_id in candidate_ids:
        try:
            lines = (run_dir / f"{candidate_id}.res").read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            continue
        for line in lines:
            tokens = line.split()
            if tokens[:4] == ["REM", "ML", "Relax", "steps"] and len(tokens) == 5:
                try:
                    steps.append(int(tokens[4]))
                except ValueError:
                    pass
            elif tokens[:4] == ["REM", "ML", "Relax", "converged"] and len(tokens) == 5:
                convergence.append(tokens[4].lower() == "true")
    return {
        "optimization_step_count": len(steps),
        "average_optimization_steps": round(sum(steps) / len(steps), 6) if steps else None,
        "min_optimization_steps": min(steps) if steps else None,
        "max_optimization_steps": max(steps) if steps else None,
        "convergence_record_count": len(convergence),
        "converged_count": sum(convergence),
        "convergence_rate": round(sum(convergence) / len(convergence), 6) if convergence else None,
    }


def collect_candidate_cells(formula_dir: Path) -> list[Path]:
    """Return frozen generated cells for one formula in stable order."""
    generation_dir = formula_dir.resolve() / "generation"
    if not generation_dir.is_dir():
        raise FileNotFoundError(f"候选结构目录不存在：{generation_dir}")
    candidates = sorted(
        path for path in generation_dir.glob("*.cell") if path.is_file() and not path.name.endswith("-orig.cell")
    )
    if not candidates:
        raise FileNotFoundError(f"候选结构目录中没有 .cell 文件：{generation_dir}")
    stems = [path.stem for path in candidates]
    if len(stems) != len(set(stems)):
        raise ValueError(f"候选 ID 不唯一：{generation_dir}")
    return candidates


def create_run_id(config: RelaxationConfig, input_files: list[Path]) -> str:
    """Create a deterministic ID from effective parameters and actual input bytes."""
    payload = {
        "schema_version": 1,
        "config": config.to_dict(),
        "inputs": [{"candidate_id": path.stem, "sha256": _sha256(path)} for path in input_files],
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def build_ap_relax_command(
    config: RelaxationConfig, workdir: Path, ap_executable: str = "ap"
) -> list[str]:
    """Map validated project parameters to the public AP relax CLI."""
    command = [
        ap_executable,
        "run",
        "relax",
        "--cell",
        "inputs/*.cell",
        "--code",
        "ml",
        "--calculator",
        config.calculator,
        "--workdir",
        str(workdir.resolve()),
        "--optimizer",
        config.optimizer,
        "--fmax",
        str(config.fmax),
        "--max-iterations",
        str(config.max_iterations),
        "--pressure",
        str(config.pressure_gpa),
    ]
    if config.backend == "torch_sim":
        command.extend(["--batch-size", str(config.batch_size)])
        if config.device is not None:
            command.extend(["--device", config.device])
    if config.keep:
        command.append("--keep")
    if config.pack:
        command.append("--pack")
    if config.singlepoint:
        command.append("--singlepoint")
    return command


def build_relaxation_environment(config: RelaxationConfig) -> dict[str, str]:
    """Return a child-process environment without mutating the parent process."""
    environment = os.environ.copy()
    array_job_id = environment.get("SLURM_ARRAY_JOB_ID")
    array_task_id = environment.get("SLURM_ARRAY_TASK_ID")
    precise_job_id = None
    if array_job_id and array_task_id is not None:
        precise_job_id = f"{array_job_id}_{array_task_id}"
        environment["SLURM_JOB_ID"] = precise_job_id
    if config.omp_num_threads is not None:
        environment["OMP_NUM_THREADS"] = str(config.omp_num_threads)
    if config.mkl_num_threads is not None:
        environment["MKL_NUM_THREADS"] = str(config.mkl_num_threads)
    if config.symmetrix_cache is not None:
        cache_path = Path(config.symmetrix_cache).expanduser().resolve()
        if precise_job_id is not None:
            cache_path /= precise_job_id
        environment["AIRSSPY_SYMMETRIX_CACHE"] = str(cache_path)
    return environment


def relax_formula(
    formula: str,
    structures_root: Path,
    config: RelaxationConfig,
    ap_executable: str = "ap",
    retry_incomplete: bool = False,
) -> RelaxationResult:
    """Relax the frozen candidate library for one formula with AP."""
    _validate_path_component(formula, "formula")
    executable = _resolve_executable(ap_executable)
    formula_dir = structures_root.resolve() / formula
    input_files = collect_candidate_cells(formula_dir)
    run_id = create_run_id(config, input_files)
    run_dir = formula_dir / "relax" / config.backend / run_id
    lock_path = run_dir.parent / ".locks" / f"{run_id}.lock"
    with file_lock(lock_path, blocking=False):
        return _relax_formula_locked(
            formula, config, executable, input_files, run_id, run_dir, retry_incomplete
        )


def relax_formula_shard(
    formula: str,
    structures_root: Path,
    config: RelaxationConfig,
    shard_index: int,
    shard_count: int,
    start: int,
    stop: int,
    ap_executable: str = "ap",
    retry_incomplete: bool = False,
) -> RelaxationResult:
    """Relax one deterministic slice and publish its outputs into the formula run."""
    _validate_path_component(formula, "formula")
    executable = _resolve_executable(ap_executable)
    formula_dir = structures_root.resolve() / formula
    all_inputs = collect_candidate_cells(formula_dir)
    if shard_index < 0 or shard_count < 1 or shard_index >= shard_count:
        raise ValueError(f"分片索引无效：{shard_index}/{shard_count}")
    if start < 0 or stop <= start or stop > len(all_inputs):
        raise ValueError(f"分片范围无效：{start}:{stop}，候选数 {len(all_inputs)}")
    shard_inputs = all_inputs[start:stop]
    run_id = create_run_id(config, all_inputs)
    run_dir = formula_dir / "relax" / config.backend / run_id
    shard_dir = run_dir / "shards" / f"{shard_index:04d}"
    lock_path = run_dir / ".locks" / f"shard-{shard_index:04d}.lock"
    with file_lock(lock_path, blocking=False):
        result = _relax_formula_locked(
            formula, config, executable, shard_inputs, run_id, shard_dir, retry_incomplete
        )
        _publish_shard_results(shard_dir, run_dir, [path.stem for path in shard_inputs], shard_index)
    _refresh_sharded_summary(formula, config, run_id, run_dir, all_inputs, shard_count)
    return RelaxationResult(
        formula, config.backend, run_id, run_dir, len(shard_inputs),
        len(valid_relaxation_result_ids(run_dir, [path.stem for path in shard_inputs])),
        result.returncode, result.success, result.skipped, result.error
    )


def _relax_formula_locked(
    formula: str, config: RelaxationConfig, executable: str, input_files: list[Path], run_id: str,
    run_dir: Path, retry_incomplete: bool
) -> RelaxationResult:
    expected_ids = [path.stem for path in input_files]
    if run_dir.exists():
        _promote_valid_working_results(run_dir, expected_ids)
    existing = _completed_result(formula, config, run_id, run_dir, input_files)
    if existing is not None:
        return existing
    config.validate_local_assets()
    completed_ids = valid_relaxation_result_ids(run_dir, expected_ids) if run_dir.exists() else set()
    pending_files = [path for path in input_files if path.stem not in completed_ids]
    if run_dir.exists():
        if not retry_incomplete:
            raise FileExistsError(f"弛豫目录已存在但结果不完整，请检查后再处理：{run_dir}")
        attempt_dir = _archive_attempt_metadata(run_dir)
        print(f"{formula}：保留 {len(completed_ids)} 个已有结果，归档上次记录 → {attempt_dir}")
    if not pending_files:
        return _finalize_recovered_run(formula, config, run_id, run_dir, input_files)

    working_dir = run_dir / ".working"
    if working_dir.exists():
        shutil.rmtree(working_dir)
    inputs_dir = working_dir / "inputs"
    inputs_dir.mkdir(parents=True)
    for source in pending_files:
        shutil.copy2(source, inputs_dir / source.name)

    command = build_ap_relax_command(config, working_dir, executable)
    environment = build_relaxation_environment(config)
    started_at = _utc_now()
    started_monotonic = time.monotonic()
    started_usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    run_record = {
        "schema_version": 1,
        "status": "RUNNING",
        "run_id": run_id,
        "formula": formula,
        "config": config.to_dict(),
        "command": command,
        "inputs": [
            {"candidate_id": path.stem, "source": str(path.resolve()), "sha256": _sha256(path)} for path in input_files
        ],
        "completed_before_attempt": sorted(completed_ids),
        "attempt_candidate_ids": [path.stem for path in pending_files],
        "environment": {
            "python_executable": sys.executable,
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "ap_executable": executable,
            "ap_version": _read_ap_version(executable),
            "OMP_NUM_THREADS": environment.get("OMP_NUM_THREADS"),
            "MKL_NUM_THREADS": environment.get("MKL_NUM_THREADS"),
            "AIRSSPY_SYMMETRIX_CACHE": environment.get("AIRSSPY_SYMMETRIX_CACHE"),
        },
        "started_at": started_at,
    }
    _write_json(run_dir / "run.json", run_record)

    returncode = -1
    execution_error = ""
    log_path = run_dir / "ap.log"
    interrupted_signal = None
    process = None
    previous_handlers = {}

    def handle_signal(signum, _frame) -> None:
        nonlocal interrupted_signal
        interrupted_signal = signum
        if process is not None and process.poll() is None:
            try:
                os.killpg(process.pid, signum)
            except ProcessLookupError:
                pass

    try:
        if threading.current_thread() is threading.main_thread():
            for signum in (signal.SIGTERM, signal.SIGINT):
                previous_handlers[signum] = signal.getsignal(signum)
                signal.signal(signum, handle_signal)
        with log_path.open("w", encoding="utf-8") as log_handle:
            process = subprocess.Popen(
                command,
                cwd=working_dir,
                env=environment,
                text=True,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            returncode = process.wait()
    except OSError as error:
        execution_error = str(error)
        log_path.write_text(execution_error + "\n", encoding="utf-8")
    finally:
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)

    _promote_valid_working_results(run_dir, expected_ids)
    produced_ids = sorted(valid_relaxation_result_ids(run_dir, expected_ids))
    missing_ids = [candidate_id for candidate_id in expected_ids if candidate_id not in produced_ids]
    success = returncode == 0 and interrupted_signal is None and not missing_ids
    if success and config.pack:
        _write_packed_results(run_dir, expected_ids)
    status = "COMPLETE" if success else "INTERRUPTED" if interrupted_signal is not None else "PARTIAL"
    if not success and interrupted_signal is None and not produced_ids:
        status = "FAILED"
    error = execution_error
    if interrupted_signal is not None:
        error = f"收到 {signal.Signals(interrupted_signal).name}，已保存可恢复结果"
    if not error and returncode:
        error = f"ap 执行失败，退出码：{returncode}"
    if missing_ids:
        missing_text = ", ".join(missing_ids[:10]) + (" ..." if len(missing_ids) > 10 else "")
        error = f"{error + '；' if error else ''}缺少 {len(missing_ids)} 个结果：{missing_text}"
    finished_at = _utc_now()
    elapsed_seconds = round(time.monotonic() - started_monotonic, 6)
    finished_usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu_seconds = round(
        finished_usage.ru_utime + finished_usage.ru_stime - started_usage.ru_utime - started_usage.ru_stime, 6
    )
    allocated_cpus = _allocated_cpus(config)
    prior_elapsed, prior_attempts = _archived_attempt_metrics(run_dir)
    prior_cpu_seconds = _archived_metric_total(run_dir, "cpu_seconds")
    cumulative_elapsed = round(prior_elapsed + elapsed_seconds, 6)
    cumulative_cpu = round(prior_cpu_seconds + cpu_seconds, 6)
    relaxation_metrics = _relaxation_metrics(run_dir, produced_ids)
    summary = {
        "schema_version": 1,
        "status": status,
        "run_id": run_id,
        "formula": formula,
        "backend": config.backend,
        "input_count": len(input_files),
        "output_count": len(produced_ids),
        "missing_candidate_ids": missing_ids,
        "ap_returncode": returncode,
        "signal": signal.Signals(interrupted_signal).name if interrupted_signal is not None else None,
        "packed_res": str(run_dir / "packed.res") if (run_dir / "packed.res").is_file() else None,
        "error": error,
        "started_at": started_at,
        "finished_at": finished_at,
        "elapsed_seconds": elapsed_seconds,
        "cumulative_elapsed_seconds": cumulative_elapsed,
        "average_seconds_per_structure": round(cumulative_elapsed / len(input_files), 6),
        "cpu_seconds": cpu_seconds,
        "cumulative_cpu_seconds": cumulative_cpu,
        "cpu_core_hours": round(cumulative_cpu / 3600, 6),
        "allocated_cpus": allocated_cpus,
        "cpu_efficiency_percent": round(cpu_seconds / (elapsed_seconds * allocated_cpus) * 100, 3)
        if elapsed_seconds > 0 else None,
        "peak_rss_mb": round(finished_usage.ru_maxrss / 1024, 3),
        "batch_size": config.batch_size,
        "omp_num_threads": config.omp_num_threads,
        "mkl_num_threads": config.mkl_num_threads,
        "success_rate": round(len(produced_ids) / len(input_files), 6),
        "attempt_count": prior_attempts + 1,
        "retry_count": prior_attempts,
        **relaxation_metrics,
    }
    _write_json(run_dir / "summary.json", summary)
    run_record["status"] = status
    run_record["finished_at"] = summary["finished_at"]
    run_record["elapsed_seconds"] = summary["elapsed_seconds"]
    run_record["cumulative_elapsed_seconds"] = summary["cumulative_elapsed_seconds"]
    run_record["attempt_count"] = summary["attempt_count"]
    run_record["metrics"] = {key: summary[key] for key in _METRIC_KEYS if key in summary}
    _write_json(run_dir / "run.json", run_record)
    return RelaxationResult(
        formula, config.backend, run_id, run_dir, len(input_files), len(produced_ids), returncode, success, error=error
    )


def relax_formulas(
    formulas: Iterable[str],
    structures_root: Path,
    config: RelaxationConfig,
    max_workers: int = 1,
    ap_executable: str = "ap",
    retry_incomplete: bool = False,
) -> list[RelaxationResult]:
    """Relax unique formulas, optionally using independent AP subprocesses."""
    if max_workers < 1:
        raise ValueError("max_workers 必须大于 0。")
    if config.backend == "torch_sim" and config.device and config.device.startswith("cuda") and max_workers > 1:
        raise ValueError("单 GPU torch_sim 运行要求 max_workers=1；多 GPU 请使用独立任务分配设备。")
    executable = _resolve_executable(ap_executable)
    unique_formulas = list(dict.fromkeys(formula.strip() for formula in formulas if formula.strip()))
    if not unique_formulas:
        raise ValueError("没有可执行的化学式。")
    relax = partial(
        _relax_formula_safely, structures_root=structures_root, config=config, ap_executable=executable,
        retry_incomplete=retry_incomplete
    )
    if max_workers == 1 or len(unique_formulas) < 2:
        results = [relax(formula) for formula in unique_formulas]
    else:
        with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="airss-relax") as executor:
            results = list(executor.map(relax, unique_formulas))
    for result in results:
        if result.success:
            action = "已跳过" if result.skipped else "完成"
            print(f"{result.formula}：弛豫{action}，{result.output_count}/{result.input_count} → {result.run_dir}")
        else:
            print(f"{result.formula}：弛豫失败：{result.error}")
    return results


def _relax_formula_safely(
    formula: str, structures_root: Path, config: RelaxationConfig, ap_executable: str,
    retry_incomplete: bool = False
) -> RelaxationResult:
    try:
        return relax_formula(formula, structures_root, config, ap_executable, retry_incomplete)
    except Exception as error:
        return RelaxationResult(
            formula, config.backend, "", structures_root / formula / "relax", 0, 0, -1, False, error=str(error)
        )


def _archive_attempt_metadata(run_dir: Path) -> Path:
    attempts_root = run_dir / "attempts"
    attempts_root.mkdir(parents=True, exist_ok=True)
    attempt = len(list(attempts_root.glob("attempt-*"))) + 1
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    destination = attempts_root / f"attempt-{attempt:04d}-{timestamp}"
    destination.mkdir()
    for name in ("run.json", "summary.json", "ap.log", "packed.res", ".working"):
        source = run_dir / name
        if source.exists():
            source.replace(destination / name)
    invalid_dir = destination / "invalid-results"
    for result in run_dir.glob("*.res"):
        if result.name == "packed.res" or validate_relaxation_result(result, result.stem)[0]:
            continue
        invalid_dir.mkdir(exist_ok=True)
        result.replace(invalid_dir / result.name)
    return destination


def _write_packed_results(run_dir: Path, candidate_ids: list[str]) -> None:
    temporary = run_dir / "packed.res.tmp"
    with temporary.open("wb") as output:
        for candidate_id in candidate_ids:
            data = (run_dir / f"{candidate_id}.res").read_bytes()
            output.write(data)
            if data and not data.endswith(b"\n"):
                output.write(b"\n")
    temporary.replace(run_dir / "packed.res")


def _publish_shard_results(shard_dir: Path, run_dir: Path, candidate_ids: list[str], shard_index: int) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    for candidate_id in candidate_ids:
        result = shard_dir / f"{candidate_id}.res"
        if not result.is_file() or not validate_relaxation_result(result, candidate_id)[0]:
            continue
        for source in shard_dir.glob(f"{candidate_id}.*"):
            if not source.is_file():
                continue
            destination = run_dir / source.name
            temporary = run_dir / f".{source.name}.shard-{shard_index:04d}.tmp"
            shutil.copy2(source, temporary)
            temporary.replace(destination)


def _refresh_sharded_summary(
    formula: str, config: RelaxationConfig, run_id: str, run_dir: Path,
    input_files: list[Path], shard_count: int
) -> None:
    expected_ids = [path.stem for path in input_files]
    with file_lock(run_dir / ".locks" / "finalize.lock", blocking=True):
        valid_ids = valid_relaxation_result_ids(run_dir, expected_ids)
        shard_summaries = []
        for path in sorted((run_dir / "shards").glob("*/summary.json")):
            try:
                shard_summaries.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
        complete = valid_ids == set(expected_ids)
        if complete and config.pack:
            _write_packed_results(run_dir, expected_ids)
        elapsed_values = [item.get("elapsed_seconds") for item in shard_summaries]
        cpu_values = [item.get("cumulative_cpu_seconds") for item in shard_summaries]
        rss_values = [item.get("peak_rss_mb") for item in shard_summaries]
        elapsed = sum(float(value) for value in elapsed_values if isinstance(value, (int, float)))
        cpu_seconds = sum(float(value) for value in cpu_values if isinstance(value, (int, float)))
        peak_rss = max((float(value) for value in rss_values if isinstance(value, (int, float))), default=None)
        missing_ids = [candidate_id for candidate_id in expected_ids if candidate_id not in valid_ids]
        summary = {
            "schema_version": 2, "status": "COMPLETE" if complete else "PARTIAL", "run_id": run_id,
            "formula": formula, "backend": config.backend, "input_count": len(expected_ids),
            "output_count": len(valid_ids), "missing_candidate_ids": missing_ids,
            "shard_count": shard_count, "completed_shard_count": sum(
                item.get("status") == "COMPLETE" for item in shard_summaries
            ),
            "batch_size": config.batch_size, "shard_size": config.shard_size,
            "omp_num_threads": config.omp_num_threads, "mkl_num_threads": config.mkl_num_threads,
            "cumulative_elapsed_seconds": round(elapsed, 6), "cumulative_cpu_seconds": round(cpu_seconds, 6),
            "cpu_core_hours": round(cpu_seconds / 3600, 6), "peak_rss_mb": peak_rss,
            "success_rate": round(len(valid_ids) / len(expected_ids), 6),
            "packed_res": str(run_dir / "packed.res") if (run_dir / "packed.res").is_file() else None,
            "updated_at": _utc_now(), "error": "" if complete else f"缺少 {len(missing_ids)} 个结果"
        }
        _write_json(run_dir / "summary.json", summary)
        _write_json(run_dir / "run.json", {
            "schema_version": 2, "status": summary["status"], "run_id": run_id, "formula": formula,
            "backend": config.backend, "config": config.to_dict(), "shard_count": shard_count,
            "updated_at": summary["updated_at"]
        })


def validate_relaxation_result(path: Path, candidate_id: str) -> tuple[bool, str]:
    """Validate the minimum complete SHELX/AIRSS result envelope before reuse."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        return False, str(error)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or not lines[0].startswith(f"TITL {candidate_id} "):
        return False, "TITL candidate ID 不匹配"
    if lines[-1] != "END":
        return False, "缺少末尾 END"
    if not any(line.startswith("CELL ") for line in lines):
        return False, "缺少 CELL"
    if not any(line.startswith("SFAC ") for line in lines):
        return False, "缺少 SFAC"
    return True, ""


def valid_relaxation_result_ids(run_dir: Path, candidate_ids: list[str]) -> set[str]:
    valid = set()
    for candidate_id in candidate_ids:
        for root in (run_dir, run_dir / ".working"):
            path = root / f"{candidate_id}.res"
            if path.is_file() and validate_relaxation_result(path, candidate_id)[0]:
                valid.add(candidate_id)
                break
    return valid


def _promote_valid_working_results(run_dir: Path, candidate_ids: list[str]) -> None:
    working_dir = run_dir / ".working"
    if not working_dir.is_dir():
        return
    for candidate_id in candidate_ids:
        result = working_dir / f"{candidate_id}.res"
        if not result.is_file() or not validate_relaxation_result(result, candidate_id)[0]:
            continue
        for source in working_dir.glob(f"{candidate_id}.*"):
            if source.is_file():
                source.replace(run_dir / source.name)


def _finalize_recovered_run(
    formula: str, config: RelaxationConfig, run_id: str, run_dir: Path, input_files: list[Path]
) -> RelaxationResult:
    expected_ids = [path.stem for path in input_files]
    if config.pack:
        _write_packed_results(run_dir, expected_ids)
    timestamp = _utc_now()
    prior_elapsed, prior_attempts = _archived_attempt_metrics(run_dir)
    cumulative_cpu = round(_archived_metric_total(run_dir, "cpu_seconds"), 6)
    metrics = _relaxation_metrics(run_dir, expected_ids)
    summary = {
        "schema_version": 1, "status": "COMPLETE", "run_id": run_id, "formula": formula,
        "backend": config.backend, "input_count": len(input_files), "output_count": len(input_files),
        "missing_candidate_ids": [], "ap_returncode": 0,
        "packed_res": str(run_dir / "packed.res") if config.pack else None,
        "error": "", "started_at": timestamp, "finished_at": timestamp, "elapsed_seconds": 0.0,
        "cumulative_elapsed_seconds": round(prior_elapsed, 6), "attempt_count": prior_attempts + 1,
        "average_seconds_per_structure": round(prior_elapsed / len(input_files), 6), "cpu_seconds": 0.0,
        "cumulative_cpu_seconds": cumulative_cpu, "cpu_core_hours": round(cumulative_cpu / 3600, 6),
        "allocated_cpus": _allocated_cpus(config), "cpu_efficiency_percent": None, "peak_rss_mb": None,
        "batch_size": config.batch_size, "omp_num_threads": config.omp_num_threads,
        "mkl_num_threads": config.mkl_num_threads, "success_rate": 1.0, "retry_count": prior_attempts,
        "recovered_without_ap": True, **metrics,
    }
    _write_json(run_dir / "summary.json", summary)
    _write_json(run_dir / "run.json", {**summary, "config": config.to_dict()})
    return RelaxationResult(formula, config.backend, run_id, run_dir, len(input_files), len(input_files), 0, True)


def _archived_attempt_metrics(run_dir: Path) -> tuple[float, int]:
    elapsed = 0.0
    attempts = 0
    for summary_path in sorted((run_dir / "attempts").glob("attempt-*/summary.json")):
        attempts += 1
        try:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        value = summary.get("elapsed_seconds")
        if isinstance(value, (int, float)) and value >= 0:
            elapsed += float(value)
            continue
        try:
            started = datetime.fromisoformat(str(summary["started_at"]))
            finished = datetime.fromisoformat(str(summary["finished_at"]))
        except (KeyError, TypeError, ValueError):
            continue
        elapsed += max(0.0, (finished - started).total_seconds())
    return elapsed, attempts


def _archived_metric_total(run_dir: Path, field: str) -> float:
    total = 0.0
    for summary_path in sorted((run_dir / "attempts").glob("attempt-*/summary.json")):
        try:
            value = json.loads(summary_path.read_text(encoding="utf-8")).get(field)
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(value, (int, float)) and value >= 0:
            total += float(value)
    return total


def _completed_result(
    formula: str,
    config: RelaxationConfig,
    run_id: str,
    run_dir: Path,
    input_files: list[Path],
) -> RelaxationResult | None:
    summary_path = run_dir / "summary.json"
    if not summary_path.is_file():
        return None
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    expected_ids = [path.stem for path in input_files]
    if summary.get("status") != "COMPLETE" or valid_relaxation_result_ids(run_dir, expected_ids) != set(expected_ids):
        return None
    return RelaxationResult(
        formula, config.backend, run_id, run_dir, len(input_files), len(input_files),
        int(summary.get("ap_returncode", 0)), True, skipped=True
    )


def _resolve_executable(executable: str) -> str:
    resolved = shutil.which(executable)
    if resolved is None:
        raise FileNotFoundError(
            f"找不到 ap 命令：{executable}。请先执行 source /home/taokuijun/.Structure-search/bin/activate。"
        )
    return str(Path(resolved).resolve())


def _read_ap_version(executable: str) -> str:
    try:
        result = subprocess.run(
            [executable, "--version"], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            check=False, timeout=10
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return (result.stdout or "").strip() or "unknown"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: dict[str, object]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_path_component(value: str, name: str) -> None:
    if not value or value in {".", ".."} or "/" in value or "\\" in value or "\0" in value:
        raise ValueError(f"{name} 不能用作目录名：{value!r}")
