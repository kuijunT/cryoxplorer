"""Recoverable per-formula progress checkpoints and cached counters."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from cryoxplorer.identity import identity_field
from cryoxplorer.store.commits import candidate_records
from cryoxplorer.store.common import atomic_bytes, now, write_json
from cryoxplorer.store.manifest import artifact_path, formula_paths, read_run


def progress(formula_dir: Path, *, verify: bool = True) -> dict:
    records = candidate_records(formula_dir, verify=verify)
    attempts = [record["attempt"] for record in records]
    counts = Counter(record["status"] for record in records)
    return {
        "attempted": len(records),
        "converged": counts["CONVERGED"],
        "failed": sum(counts[key] for key in ("NONCONVERGED", "INVALID", "GENERATION_FAILED")),
        "generated": counts["GENERATED"],
        "next_attempt": max(attempts, default=0) + 1,
        "statuses": dict(counts),
        "cpu_seconds": sum(row.get("cpu_seconds", 0) for row in records),
        "ap_seconds": sum(row.get("elapsed_seconds", 0) for row in records),
        "updated_at": now(),
    }


def checkpoint(
    formula_dir: Path,
    counters: dict,
    status: str,
    reason: str = "",
    *,
    activity: dict | None = None,
    cache_only: bool = False,
) -> dict:
    record = {**counters, "status": status, "reason": reason, "updated_at": now()}
    # Optional activity is UI-only: never copy it into result summaries or authoritative records.
    write_json(formula_dir / "progress.json", {**record, **({"activity": activity} if activity else {})})
    if cache_only:
        return record
    manifest = read_run(formula_dir.parent)
    if manifest["spec"].get("mode") != "generate":
        output, relaxation = formula_paths(formula_dir)
        artifact_path(formula_dir, (relaxation / "summary.json").relative_to(output).as_posix())
        summary = {
            **record,
            identity_field(manifest["spec"]): formula_dir.name,
            "run_id": manifest["run_id"],
            "backend": manifest["spec"]["relaxation"]["backend"],
            "input_count": record.get("attempted", 0) - record.get("statuses", {}).get("GENERATION_FAILED", 0),
            "output_count": record.get("converged", 0),
            "failed_count": record.get("failed", 0),
            "converged_count": record.get("converged", 0),
            "target_successes": manifest["spec"].get("target_successes"),
            "goal_reached": reason == "target_reached",
        }
        write_json(
            relaxation / "run.json", {**summary, "config": manifest["spec"], "control_run": str(formula_dir.parent)}
        )
        write_json(relaxation / "summary.json", summary)
        if status != "RUNNING":
            artifact_path(formula_dir, (relaxation / "packed.res").relative_to(output).as_posix())
            rows = candidate_records(formula_dir, verify=False)
            atomic_bytes(
                relaxation / "packed.res",
                b"".join(
                    artifact_path(formula_dir, row["result_path"]).read_bytes()
                    for row in rows
                    if row["status"] == "CONVERGED"
                ),
            )
    return record


def cached_progress(formula_dir: Path) -> dict:
    try:
        record = json.loads((formula_dir / "progress.json").read_text())
        if not isinstance(record, dict):
            raise ValueError("Invalid progress cache")
        return record
    except (OSError, ValueError):
        return {"status": "PENDING", "attempted": 0, "converged": 0, "failed": 0}
