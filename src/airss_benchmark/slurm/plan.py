"""Create immutable Slurm plans and deterministic formula/shard task mappings."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
from collections import defaultdict
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from pymatgen.core import Composition

from airss_benchmark.relaxation.config import get_relaxation_config

PLAN_SCHEMA_VERSION = 2
TASK_COLUMNS = ("task_index", "task_id", "formula", "system_ids", "difficulties")
RELAXATION_TASK_COLUMNS = (
    "task_index", "formula_task_index", "task_id", "formula", "shard_index", "shard_count", "start", "stop"
)
OPTIONAL_COLUMNS = ("system_id", "difficulty", "material_id", "reference_cif")


def create_plan(
    csv_paths: Iterable[Path], candidate_count: int, seed_cell: Path, backends: Iterable[str], plan_root: Path,
    structures_root: Path = Path("data/airss_structures"), activation_script: Path | None = None,
    shard_sizes: dict[str, int] | None = None, batch_sizes: dict[str, int] | None = None,
    omp_threads: dict[str, int] | None = None, pressures_gpa: dict[str, float] | None = None,
    process_chunk_sizes: dict[str, int] | None = None
) -> Path:
    """Create or reuse an immutable plan from benchmark CSV files."""
    sources = [_source_record(path) for path in csv_paths]
    if not sources:
        raise ValueError("至少需要一个 --csv。")
    if candidate_count < 1:
        raise ValueError("--candidate-count 必须大于 0。")
    seed_cell = seed_cell.expanduser().resolve()
    if not seed_cell.is_file():
        raise FileNotFoundError(f"找不到 seed cell：{seed_cell}")
    backend_names = sorted(set(backends))
    if not backend_names:
        backend_names = ["torch_sim"]
    shard_sizes = shard_sizes or {}
    batch_sizes = batch_sizes or {}
    process_chunk_sizes = process_chunk_sizes or {}
    omp_threads = omp_threads or {}
    pressures_gpa = pressures_gpa or {}
    unknown_overrides = (
        set(shard_sizes) | set(batch_sizes) | set(process_chunk_sizes) | set(omp_threads) | set(pressures_gpa)
    ) - set(backend_names)
    if unknown_overrides:
        raise ValueError(f"参数覆盖包含未配置 backend：{', '.join(sorted(unknown_overrides))}")
    relaxation_configs = {}
    for name in backend_names:
        overrides = {}
        if name in shard_sizes:
            overrides["shard_size"] = shard_sizes[name]
        if name in batch_sizes:
            overrides["batch_size"] = batch_sizes[name]
        if name in process_chunk_sizes:
            overrides["process_chunk_size"] = process_chunk_sizes[name]
        if name in omp_threads:
            overrides["omp_num_threads"] = omp_threads[name]
        if name in pressures_gpa:
            overrides["pressure_gpa"] = pressures_gpa[name]
        relaxation_configs[name] = replace(get_relaxation_config(name), **overrides).to_dict()
    tasks = _read_tasks(sources)
    structures_root = structures_root.expanduser().resolve()
    activation_script = (
        activation_script or Path("/home/taokuijun/.Structure-search/bin/activate")
    ).expanduser().resolve()
    identity = {
        "schema_version": PLAN_SCHEMA_VERSION,
        "sources": sources,
        "tasks": tasks,
        "candidate_count": candidate_count,
        "seed_cell": {"path": str(seed_cell), "sha256": sha256_file(seed_cell)},
        "structures_root": str(structures_root),
        "activation_script": str(activation_script),
        "relaxation_configs": relaxation_configs,
    }
    canonical = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    plan_id = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    plan_dir = plan_root.expanduser().resolve() / plan_id
    plan = {
        "schema_version": PLAN_SCHEMA_VERSION, "plan_id": plan_id, "created_at": _utc_now(), "identity": identity
    }
    if plan_dir.exists():
        _validate_existing_plan(plan_dir, identity, tasks)
        return plan_dir

    plan_dir.mkdir(parents=True)
    for name in ("inputs", "submissions", "scripts", "logs"):
        (plan_dir / name).mkdir()
    for index, source in enumerate(sources):
        source_path = Path(source["path"])
        snapshot_name = f"{index:03d}-{source_path.name}"
        shutil.copy2(source_path, plan_dir / "inputs" / snapshot_name)
    _write_tasks(plan_dir / "tasks.tsv", tasks)
    for backend, config in relaxation_configs.items():
        _write_relaxation_tasks(
            plan_dir / f"relaxation-tasks-{backend}.tsv", tasks, candidate_count, int(config["shard_size"])
        )
    _write_json(plan_dir / "plan.json", plan)
    return plan_dir


def load_plan(plan_dir: Path) -> dict[str, Any]:
    """Load a plan only after validating its schema and directory identity."""
    plan_path = plan_dir.expanduser().resolve() / "plan.json"
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise FileNotFoundError(f"找不到计划文件：{plan_path}") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"计划 JSON 无效：{plan_path}: {error}") from error
    if plan.get("schema_version") != PLAN_SCHEMA_VERSION or not isinstance(plan.get("identity"), dict):
        raise ValueError(f"不支持的计划 Schema：{plan_path}")
    if plan.get("plan_id") != plan_dir.expanduser().resolve().name:
        raise ValueError(f"计划 ID 与目录名不一致：{plan_path}")
    return plan


def load_tasks(plan_dir: Path) -> list[dict[str, Any]]:
    """Load formula tasks and reject reordered or non-contiguous indices."""
    plan_dir = plan_dir.expanduser().resolve()
    load_plan(plan_dir)
    path = plan_dir / "tasks.tsv"
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle, delimiter="\t"))
    except FileNotFoundError as error:
        raise FileNotFoundError(f"找不到任务文件：{path}") from error
    if not rows or tuple(rows[0]) != TASK_COLUMNS:
        raise ValueError(f"任务文件表头无效：{path}")
    tasks = []
    for expected_index, row in enumerate(rows):
        if int(row["task_index"]) != expected_index:
            raise ValueError(f"任务索引不连续：{path}")
        tasks.append({
            "task_index": expected_index, "task_id": row["task_id"], "formula": row["formula"],
            "system_ids": _split_values(row["system_ids"]), "difficulties": _split_values(row["difficulties"])
        })
    return tasks


def load_relaxation_tasks(plan_dir: Path, backend: str) -> list[dict[str, Any]]:
    """Load the immutable structure-shard mapping for one relaxation backend."""
    plan_dir = plan_dir.expanduser().resolve()
    plan = load_plan(plan_dir)
    if backend not in plan["identity"]["relaxation_configs"]:
        raise ValueError(f"backend 未在计划中配置：{backend!r}")
    path = plan_dir / f"relaxation-tasks-{backend}.tsv"
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle, delimiter="\t"))
    except FileNotFoundError as error:
        raise FileNotFoundError(f"找不到弛豫分片任务文件：{path}") from error
    if not rows or tuple(rows[0]) != RELAXATION_TASK_COLUMNS:
        raise ValueError(f"弛豫分片任务文件表头无效：{path}")
    candidate_count = int(plan["identity"]["candidate_count"])
    shard_size = int(plan["identity"]["relaxation_configs"][backend]["shard_size"])
    shard_count = (candidate_count + shard_size - 1) // shard_size
    formula_tasks = plan["identity"]["tasks"]
    if len(rows) != len(formula_tasks) * shard_count:
        raise ValueError(f"弛豫分片任务数量无效：{path}")
    tasks = []
    for expected_index, row in enumerate(rows):
        task = {name: int(row[name]) for name in (
            "task_index", "formula_task_index", "shard_index", "shard_count", "start", "stop"
        )}
        formula_task_index, shard_index = divmod(expected_index, shard_count)
        expected_start = shard_index * shard_size
        expected_stop = min(expected_start + shard_size, candidate_count)
        valid_mapping = (
            task["formula_task_index"] == formula_task_index and task["shard_index"] == shard_index
            and task["shard_count"] == shard_count and task["start"] == expected_start
            and task["stop"] == expected_stop and row["formula"] == formula_tasks[formula_task_index]["formula"]
        )
        if task["task_index"] != expected_index or not valid_mapping:
            raise ValueError(f"弛豫分片任务无效：{path}:{expected_index + 2}")
        task.update({"task_id": row["task_id"], "formula": row["formula"]})
        tasks.append(task)
    return tasks


def sha256_file(path: Path) -> str:
    """Hash a file incrementally so large inputs do not need to fit in memory."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _source_record(path: Path) -> dict[str, str]:
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"找不到 CSV：{resolved}")
    return {"path": str(resolved), "sha256": sha256_file(resolved)}


def _read_tasks(sources: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Merge CSV records into unique, formula-keyed tasks with stable IDs."""
    records_by_formula: dict[str, list[dict[str, str]]] = defaultdict(list)
    seen_records: set[tuple[str, ...]] = set()
    system_records: dict[str, tuple[str, ...]] = {}
    for source in sources:
        path = Path(source["path"])
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None or "formula" not in reader.fieldnames:
                raise ValueError(f"{path} 缺少必需列：formula")
            for row_number, row in enumerate(reader, start=2):
                formula = _normalize_formula(row.get("formula", ""), path, row_number)
                record = {name: (row.get(name) or "").strip() for name in OPTIONAL_COLUMNS}
                signature = (formula,) + tuple(record[name] for name in OPTIONAL_COLUMNS)
                system_id = record["system_id"]
                if system_id and system_id in system_records and system_records[system_id] != signature:
                    raise ValueError(f"system_id {system_id!r} 在 CSV 中存在冲突记录。")
                if system_id:
                    system_records[system_id] = signature
                if signature not in seen_records:
                    records_by_formula[formula].append(record)
                    seen_records.add(signature)
    if not records_by_formula:
        raise ValueError("CSV 中没有可执行的化学式。")

    tasks = []
    for index, formula in enumerate(sorted(records_by_formula)):
        records = records_by_formula[formula]
        system_ids = sorted({record["system_id"] for record in records if record["system_id"]})
        difficulties = sorted({record["difficulty"] for record in records if record["difficulty"]})
        task_payload = {"formula": formula, "records": records}
        canonical = json.dumps(task_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        tasks.append({
            "task_index": index, "task_id": hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16],
            "formula": formula, "system_ids": system_ids, "difficulties": difficulties, "records": records
        })
    return tasks


def _normalize_formula(value: str, path: Path, row_number: int) -> str:
    value = value.strip()
    if not value:
        raise ValueError(f"{path}:{row_number} 的 formula 为空。")
    try:
        formula = Composition(value).reduced_formula
    except Exception as error:
        raise ValueError(f"{path}:{row_number} 的 formula 无效：{value!r}") from error
    if "(" in formula or ")" in formula:
        formula = Composition(value).alphabetical_formula.replace(" ", "").replace("1", "")
    if not formula or formula in {".", ".."} or any(character in formula for character in "/\\\0\t\n"):
        raise ValueError(f"{path}:{row_number} 的规范化 formula 不能用作目录名：{formula!r}")
    return formula


def _write_tasks(path: Path, tasks: list[dict[str, Any]]) -> None:
    """Atomically write the formula-level array mapping."""
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=TASK_COLUMNS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for task in tasks:
            writer.writerow({
                "task_index": task["task_index"], "task_id": task["task_id"], "formula": task["formula"],
                "system_ids": ",".join(task["system_ids"]), "difficulties": ",".join(task["difficulties"])
            })
    temporary.replace(path)


def _write_relaxation_tasks(
    path: Path, formula_tasks: list[dict[str, Any]], candidate_count: int, shard_size: int
) -> None:
    """Expand formula tasks into a stable contiguous mapping of candidate shards."""
    rows = []
    shard_count = (candidate_count + shard_size - 1) // shard_size
    for formula_task in formula_tasks:
        for shard_index in range(shard_count):
            start = shard_index * shard_size
            stop = min(start + shard_size, candidate_count)
            payload = {
                "formula_task_id": formula_task["task_id"], "shard_index": shard_index,
                "shard_count": shard_count, "start": start, "stop": stop
            }
            canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            rows.append({
                "task_index": len(rows), "formula_task_index": formula_task["task_index"],
                "task_id": hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16],
                "formula": formula_task["formula"], "shard_index": shard_index, "shard_count": shard_count,
                "start": start, "stop": stop
            })
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=RELAXATION_TASK_COLUMNS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def _validate_existing_plan(plan_dir: Path, identity: dict[str, Any], tasks: list[dict[str, Any]]) -> None:
    """Ensure a content-addressed plan directory still matches its immutable inputs."""
    existing = load_plan(plan_dir)
    if existing["identity"] != identity:
        raise FileExistsError(f"计划目录已存在且内容不匹配：{plan_dir}")
    loaded_tasks = load_tasks(plan_dir)
    visible_keys = ("task_index", "task_id", "formula", "system_ids", "difficulties")
    expected = [{key: task[key] for key in visible_keys} for task in tasks]
    if loaded_tasks != expected:
        raise ValueError(f"已有任务快照与计划不一致：{plan_dir / 'tasks.tsv'}")
    for backend in identity["relaxation_configs"]:
        load_relaxation_tasks(plan_dir, backend)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def _split_values(value: str) -> list[str]:
    return [item for item in value.split(",") if item]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
