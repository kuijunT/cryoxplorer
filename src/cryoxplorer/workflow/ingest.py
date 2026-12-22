"""Batch planning and crash-safe ingestion of generator output into candidate commits."""

from __future__ import annotations

import shutil
from pathlib import Path

from cryoxplorer.candidates import inspect_input
from cryoxplorer.generation.registry import prepare_generator
from cryoxplorer.identity import fixed_formula, generation_formula
from cryoxplorer.store import atomic_bytes, commit_candidate, commit_path, component, digest, parse_res, write_json
from cryoxplorer.store.commits import check_replay_input


def _map_outputs(work: Path, batch: dict) -> list[dict]:
    if "entries" not in batch:
        originals = sorted(work.glob("*-orig.cell"))
        raw_files = originals or sorted(p for p in work.glob("*.cell") if p.stem != batch["formula"])
        if any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in raw_files):
            raise ValueError("Unsafe or empty AP candidate output")
        if len(raw_files) > batch["size"]:
            raise ValueError("AP generated more candidates than the reserved batch")
        batch["entries"] = [
            {
                "attempt": batch["start"] + i,
                "raw": p.name,
                "native": p.name.removesuffix("-orig.cell") if p.name.endswith("-orig.cell") else p.stem,
                "input_sha256": digest(p),
            }
            for i, p in enumerate(raw_files)
        ]
        write_json(work / "batch.json", batch)
    seen = set()
    for entry in batch["entries"]:
        attempt = entry["attempt"]
        raw, native = entry["raw"], entry["native"]
        if (
            not isinstance(raw, str)
            or not isinstance(native, str)
            or raw not in (f"{native}.cell", f"{native}-orig.cell")
            or not native
            or Path(raw).name != raw
            or type(attempt) is not int
            or attempt in seen
            or not batch["start"] <= attempt < batch["start"] + batch["size"]
        ):
            raise ValueError("Invalid in-flight candidate identity")
        seen.add(attempt)
    return batch["entries"]


def _ingest(work: Path, batch: dict, outcome: dict | None, record: dict, counters: dict) -> list[dict]:
    """Recover complete results after any crash; never count missing interrupted output as a failure."""
    from pymatgen.core import Composition

    entries = _map_outputs(work, batch)
    snapshot = counters["_shard"].snapshot if "_shard" in counters else None
    if "optimization" in record["spec"] and record["spec"]["mode"] == "replay":
        if batch["operation"] != "relax" or len(entries) != batch["size"]:
            raise ValueError("Incomplete frozen replay batch")
        for entry in entries:
            check_replay_input(
                record["spec"], work.parent.name, entry["attempt"], entry["native"], entry["input_sha256"]
            )
    final = (
        outcome is not None
        and not outcome["interrupted"]
        and outcome["reason"] != "environment_error"
        and (outcome["returncode"] == 0 or outcome["reason"] in {"divergence", "candidate_timeout"})
    )
    pending = []
    # The relax command processes a list serially. The input files exist before
    # AP starts, so they are not evidence that all candidates were attempted.
    aborted = final and outcome is not None and outcome["reason"] in {"divergence", "candidate_timeout"}
    failed_attempt = None
    if aborted and batch["operation"] == "relax":
        for entry in sorted(entries, key=lambda e: e["native"] + ".cell"):
            name = entry["native"]
            if (work / "inputs" / f"{name}.cell").is_file() and not (work / f"{name}.res").is_file():
                failed_attempt = entry["attempt"]
                break
    for entry in entries:
        attempt = entry["attempt"]
        committed = commit_path(work.parent, attempt)
        if committed.exists():
            continue
        raw = work / entry["raw"]
        if raw.is_symlink() or digest(raw) != entry["input_sha256"]:
            raise ValueError("In-flight candidate input changed")
        result = work / f"{entry['native']}.res"
        if result.is_symlink():
            raise ValueError("Unsafe in-flight result")
        parsed = None
        error = ""
        info, input_error = inspect_input(raw, record["spec"], work.parent.name)
        if input_error:
            status, error = "INVALID", input_error
        elif record["spec"]["mode"] == "generate":
            status = "GENERATED"
        else:
            try:
                parsed = parse_res(result, entry["native"])
                constraint = fixed_formula(record["spec"], work.parent.name)
                if (
                    constraint is not None
                    and Composition(parsed["composition"]).reduced_composition
                    != Composition(constraint).reduced_composition
                ):
                    raise ValueError("Result composition disagrees with formula")
                if ("tasks" in record["spec"] or record.get("optimize")) and parsed["composition"] != info[
                    "composition"
                ]:
                    raise ValueError("Result composition disagrees with actual input")
                status = "CONVERGED" if parsed["converged"] else "NONCONVERGED"
            except (OSError, ValueError, IndexError) as exception:
                parsed = None
                error = str(exception)
                if not final or (
                    aborted and failed_attempt is not None and attempt != failed_attempt and not result.exists()
                ):
                    pending.append(entry)
                    continue
                status = "INVALID"
        metadata = {
            "native_id": entry["native"],
            "reason": error or (outcome or {}).get("reason", ""),
            "elapsed_seconds": (outcome or {}).get("elapsed_seconds", 0) / max(1, batch["size"]),
            "cpu_seconds": (outcome or {}).get("cpu_seconds", 0) / max(1, batch["size"]),
        }
        if "preparation_hash" in batch:
            metadata["preparation_hash"] = batch["preparation_hash"]
        new = commit_candidate(
            work.parent,
            attempt,
            status,
            raw=raw,
            result=result if parsed else None,
            metadata=metadata,
            keep_trajectory=record["spec"]["relaxation"]["keep"],
            failed_result=result if status == "INVALID" else None,
            snapshot=snapshot,
        )
        _add_counter(counters, new)
    if outcome is None or not final:
        return pending
    if outcome["returncode"] == 0 and not aborted:
        known = {entry["attempt"] for entry in entries}
        for attempt in range(batch["start"], batch["start"] + batch["size"]):
            if attempt not in known:
                if commit_path(work.parent, attempt).exists():
                    continue
                new = commit_candidate(
                    work.parent,
                    attempt,
                    "GENERATION_FAILED",
                    snapshot=snapshot,
                    metadata={
                        "reason": "AP produced no candidate",
                        "elapsed_seconds": outcome["elapsed_seconds"] / batch["size"],
                        "cpu_seconds": outcome.get("cpu_seconds", 0) / batch["size"],
                    },
                )
                _add_counter(counters, new)
    elif not entries and outcome["reason"] in {"candidate_timeout", "divergence"}:
        # A timeout before buildcell writes its first file must still consume a bounded attempt.
        attempt = batch["start"]
        if not commit_path(work.parent, attempt).exists():
            new = commit_candidate(
                work.parent,
                attempt,
                "GENERATION_FAILED",
                snapshot=snapshot,
                metadata={
                    "reason": outcome["reason"],
                    "elapsed_seconds": outcome["elapsed_seconds"],
                    "cpu_seconds": outcome.get("cpu_seconds", 0),
                },
            )
            _add_counter(counters, new)
    return pending


def _add_counter(counters: dict, new: dict) -> None:
    if "_shard" in counters:
        counters["_shard"].committed_row(new)
    counters["attempted"] += 1
    counters["converged"] += new["status"] == "CONVERGED"
    counters["generated"] += new["status"] == "GENERATED"
    counters["failed"] += new["status"] in {"INVALID", "NONCONVERGED", "GENERATION_FAILED"}
    counters["next_attempt"] = max(counters["next_attempt"], new["attempt"] + 1)
    counters["statuses"][new["status"]] = counters["statuses"].get(new["status"], 0) + 1
    counters["cpu_seconds"] += new.get("cpu_seconds", 0)
    counters["ap_seconds"] += new.get("elapsed_seconds", 0)


def _prepare_batch(
    root: Path, record: dict, formula: str, start: int, size: int, library=None, *, workspace=None
) -> tuple[Path, dict]:
    spec = record["spec"]
    work = workspace or root / formula / ".work"
    work.mkdir()
    try:
        search_formula = generation_formula(spec, formula) if library is None else formula
        batch = {
            "formula": None if "tasks" in spec and library is not None else search_formula,
            "start": start,
            "size": size,
            "operation": "search",
        }
        if "tasks" in spec:
            batch["task_id"] = formula
        if library is not None:
            batch.update(operation="relax", entries=[])
            (work / "inputs").mkdir()
            for i, source in enumerate(library[start - 1 : start - 1 + size]):
                name = component(Path(source["path"]).stem)
                destination = work / f"{name}.cell"
                atomic_bytes(destination, Path(source["path"]).read_bytes())
                if digest(destination) != source["sha256"]:
                    raise ValueError("Frozen replay input hash mismatch")
                _, error = inspect_input(destination, spec, formula)
                if not error:
                    shutil.copyfile(destination, work / "inputs" / destination.name)
                batch["entries"].append(
                    {"attempt": start + i, "raw": destination.name, "native": name, "input_sha256": source["sha256"]}
                )
        else:
            prepare_generator(
                spec["generator"],
                search_formula,
                (root / "inputs/seed.cell").read_bytes(),
                work,
                spec.get("generator_config", {}),
            )
        write_json(work / "batch.json", batch)
    except BaseException:
        shutil.rmtree(work)
        raise
    return work, batch
