from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Iterable

from airss_benchmark.locking import file_lock
from airss_benchmark.relaxation.config import RelaxationConfig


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
    if array_job_id and array_task_id is not None:
        environment["SLURM_JOB_ID"] = f"{array_job_id}_{array_task_id}"
    if config.omp_num_threads is not None:
        environment["OMP_NUM_THREADS"] = str(config.omp_num_threads)
    if config.mkl_num_threads is not None:
        environment["MKL_NUM_THREADS"] = str(config.mkl_num_threads)
    if config.symmetrix_cache is not None:
        environment["AIRSSPY_SYMMETRIX_CACHE"] = str(Path(config.symmetrix_cache).expanduser().resolve())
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


def _relax_formula_locked(
    formula: str, config: RelaxationConfig, executable: str, input_files: list[Path], run_id: str,
    run_dir: Path, retry_incomplete: bool
) -> RelaxationResult:
    existing = _completed_result(formula, config, run_id, run_dir, input_files)
    if existing is not None:
        return existing
    config.validate_local_assets()
    completed_ids = {path.stem for path in run_dir.glob("*.res") if path.is_file()} if run_dir.exists() else set()
    pending_files = [path for path in input_files if path.stem not in completed_ids]
    if run_dir.exists():
        if not retry_incomplete:
            raise FileExistsError(f"弛豫目录已存在但结果不完整，请检查后再处理：{run_dir}")
        attempt_dir = _archive_attempt_metadata(run_dir)
        print(f"{formula}：保留 {len(completed_ids)} 个已有结果，归档上次记录 → {attempt_dir}")

    inputs_dir = run_dir / "inputs"
    if inputs_dir.exists():
        shutil.rmtree(inputs_dir)
    inputs_dir.mkdir(parents=True)
    for source in pending_files:
        shutil.copy2(source, inputs_dir / source.name)

    command = build_ap_relax_command(config, run_dir, executable)
    environment = build_relaxation_environment(config)
    started_at = _utc_now()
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
    try:
        with log_path.open("w", encoding="utf-8") as log_handle:
            completed = subprocess.run(
                command,
                cwd=run_dir,
                env=environment,
                text=True,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                check=False,
            )
        returncode = completed.returncode
    except OSError as error:
        execution_error = str(error)
        log_path.write_text(execution_error + "\n", encoding="utf-8")

    expected_ids = [path.stem for path in input_files]
    produced_ids = [candidate_id for candidate_id in expected_ids if (run_dir / f"{candidate_id}.res").is_file()]
    missing_ids = [candidate_id for candidate_id in expected_ids if candidate_id not in produced_ids]
    success = returncode == 0 and not missing_ids
    if success and config.pack:
        _write_packed_results(run_dir, expected_ids)
    status = "COMPLETE" if success else "PARTIAL" if produced_ids else "FAILED"
    error = execution_error
    if not error and returncode:
        error = f"ap 执行失败，退出码：{returncode}"
    if missing_ids:
        missing_text = ", ".join(missing_ids[:10]) + (" ..." if len(missing_ids) > 10 else "")
        error = f"{error + '；' if error else ''}缺少 {len(missing_ids)} 个结果：{missing_text}"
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
        "packed_res": str(run_dir / "packed.res") if (run_dir / "packed.res").is_file() else None,
        "error": error,
        "started_at": started_at,
        "finished_at": _utc_now(),
    }
    _write_json(run_dir / "summary.json", summary)
    run_record["status"] = status
    run_record["finished_at"] = summary["finished_at"]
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
    for name in ("run.json", "summary.json", "ap.log", "packed.res"):
        source = run_dir / name
        if source.exists():
            source.replace(destination / name)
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
    if summary.get("status") != "COMPLETE" or not all((run_dir / f"{item}.res").is_file() for item in expected_ids):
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
