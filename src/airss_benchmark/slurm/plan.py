from __future__ import annotations

import csv
import hashlib
import json
import shutil
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from pymatgen.core import Composition

from airss_benchmark.relaxation.config import get_relaxation_config

PLAN_SCHEMA_VERSION = 1
TASK_COLUMNS = ("task_index", "task_id", "formula", "system_ids", "difficulties")
OPTIONAL_COLUMNS = ("system_id", "difficulty", "material_id", "reference_cif")


def create_plan(
    csv_paths: Iterable[Path], candidate_count: int, seed_cell: Path, backends: Iterable[str], plan_root: Path,
    structures_root: Path = Path("data/airss_structures"), activation_script: Path | None = None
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
    relaxation_configs = {name: get_relaxation_config(name).to_dict() for name in backend_names}
    tasks = _read_tasks(sources)
    structures_root = structures_root.expanduser().resolve()
    activation_script = (activation_script or Path("/home/taokuijun/.Structure-search/bin/activate")).expanduser().resolve()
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
    _write_json(plan_dir / "plan.json", plan)
    return plan_dir


def load_plan(plan_dir: Path) -> dict[str, Any]:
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


def sha256_file(path: Path) -> str:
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
    if not formula or formula in {".", ".."} or any(character in formula for character in "/\\\0\t\n"):
        raise ValueError(f"{path}:{row_number} 的规范化 formula 不能用作目录名：{formula!r}")
    return formula


def _write_tasks(path: Path, tasks: list[dict[str, Any]]) -> None:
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


def _validate_existing_plan(plan_dir: Path, identity: dict[str, Any], tasks: list[dict[str, Any]]) -> None:
    existing = load_plan(plan_dir)
    if existing["identity"] != identity:
        raise FileExistsError(f"计划目录已存在且内容不匹配：{plan_dir}")
    loaded_tasks = load_tasks(plan_dir)
    visible_keys = ("task_index", "task_id", "formula", "system_ids", "difficulties")
    expected = [{key: task[key] for key in visible_keys} for task in tasks]
    if loaded_tasks != expected:
        raise ValueError(f"已有任务快照与计划不一致：{plan_dir / 'tasks.tsv'}")


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def _split_values(value: str) -> list[str]:
    return [item for item in value.split(",") if item]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
