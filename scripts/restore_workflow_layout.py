"""Copy a stopped schema-1 workflow into the restored layout without recalculating structures."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from cryoxplorer.locking import lock_is_held
from cryoxplorer.records import (
    SCHEMA,
    canonical,
    checkpoint,
    commit_candidate,
    component,
    digest,
    formula_paths,
    progress,
    write_json,
)


def restore_layout(source: Path, destination: Path) -> Path:
    """Publish a new read-only copy; missing native identities are rejected rather than guessed."""
    from cryoxplorer.ap import active_process

    source, destination = source.resolve(), destination.absolute()
    if destination.exists():
        raise FileExistsError(destination)
    if destination.is_relative_to(source):
        raise ValueError("Migration destination must be outside the source run")
    if any(path.is_symlink() for path in (destination, *destination.parents)):
        raise ValueError("Migration destination cannot contain a symlink")
    manifest = json.loads((source / "run.json").read_text())
    if manifest.get("schema_version") != 1 or manifest.get("kind") != "workflow":
        raise ValueError("Expected a schema-1 workflow")
    if manifest["config_hash"] != hashlib.sha256(canonical(manifest["spec"]).encode()).hexdigest():
        raise ValueError("Source configuration hash mismatch")
    formulas = [component(name) for name in manifest["spec"]["formulas"]]
    if not formulas or len(set(formulas)) != len(formulas):
        raise ValueError("Source formulas must be nonempty and unique")
    # Keep all formula locks until the copy has been published.
    from contextlib import ExitStack

    destination.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as locks, tempfile.TemporaryDirectory(prefix=".restore-", dir=destination.parent) as tmp:
        for formula in formulas:
            handle = locks.enter_context((source / ".locks" / f"{formula}.lock").open("rb"))
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise ValueError("Source formula worker is still active") from error
            if active_process(source / formula / ".work"):
                raise ValueError("Source still has an active AP process")
            if (source / formula / ".work").exists():
                raise ValueError("Recover the source first: an in-flight workspace is not a terminal record")
        # Slurm workers that have not started yet must also be quiescent before migration.
        if lock_is_held(source / ".locks/submission.lock"):
            raise ValueError("Source submission is active")
        submissions = [json.loads(p.read_text()) for p in (source / "submissions").glob("*.json")]
        if submissions:
            from cryoxplorer.slurm.scheduler import query_jobs

            observed = query_jobs([row["job_id"] for row in submissions])
            terminal = {"COMPLETED", "FAILED", "CANCELLED", "TIMEOUT", "OUT_OF_MEMORY", "NODE_FAIL", "PREEMPTED"}
            states = [
                observed.states.get(f"{row['job_id']}_{index - row['offset']}") or observed.states.get(row["job_id"])
                for row in submissions
                for index in row["indices"]
            ]
            if observed.errors or any(state not in terminal for state in states):
                raise ValueError("Source scheduler jobs must be confirmed terminal before migration")
        stage = Path(tmp) / "output"
        run_id = component(manifest["run_id"])
        control = stage / ".workflow" / run_id
        spec = dict(manifest["spec"], output_dir=str(stage))
        spec.setdefault("relaxation", {"backend": "symmetrix", "keep": False})
        header = {**manifest, "schema_version": SCHEMA, "spec": spec, "imported": True, "migration_source": str(source)}
        header["config_hash"] = hashlib.sha256(canonical(spec).encode()).hexdigest()
        write_json(control / "run.json", header)
        if (source / "inputs").exists():
            if any(p.is_symlink() for p in (source / "inputs").rglob("*")):
                raise ValueError("Source inputs cannot contain symlinks")
            shutil.copytree(source / "inputs", control / "inputs")
        for formula in formulas:
            directory = control / formula
            directory.mkdir()
            old_records = sorted((source / formula / "results").glob("*.json"))
            for path in old_records:
                if path.is_symlink():
                    raise ValueError("Source record cannot be a symlink")
                row = json.loads(path.read_text())
                attempt = row["attempt"]
                old_id = f"c{attempt:08d}"
                if row.get("schema_version") != 1 or row["candidate_id"] != old_id or path.stem != old_id:
                    raise ValueError("Source candidate identity mismatch")
                native = row.get("native_id") or row.get("legacy_candidate_id")
                if native is None and row["status"] != "GENERATION_FAILED":
                    raise ValueError(f"Missing native identity: {path}")
                native = component(native or f"attempt-{attempt}")
                raw = source / formula / "candidates" / f"{old_id}.cell"
                result = source / formula / "results" / f"{old_id}.res"
                for key, artifact in [
                    ("input", raw),
                    ("result", result),
                    ("extxyz", result.with_suffix(".extxyz")),
                    ("traj", result.with_suffix(".traj")),
                ]:
                    expected = row.get(key + "_sha256")
                    if expected and (artifact.is_symlink() or digest(artifact) != expected):
                        raise ValueError(f"Source artifact hash mismatch: {artifact}")
                migrated_result = None
                if "result_sha256" in row:
                    migrated_result = Path(tmp) / "converted" / formula / str(attempt) / f"{native}.res"
                    migrated_result.parent.mkdir(parents=True)
                    lines = result.read_text().splitlines(keepends=True)
                    fields = lines[0].split()
                    if fields[:2] != ["TITL", old_id]:
                        raise ValueError("Source RES identity mismatch")
                    fields[1] = native
                    lines[0] = " ".join(fields) + "\n"
                    migrated_result.write_text("".join(lines))
                    for suffix in (".extxyz", ".traj"):
                        if suffix[1:] + "_sha256" in row:
                            shutil.copyfile(result.with_suffix(suffix), migrated_result.with_suffix(suffix))
                metadata = {key: row[key] for key in ("reason", "elapsed_seconds", "cpu_seconds") if key in row}
                metadata.update(native_id=native, previous_candidate_id=old_id)
                commit_candidate(
                    directory,
                    attempt,
                    row["status"],
                    raw=raw if "input_sha256" in row else None,
                    result=migrated_result,
                    metadata=metadata,
                    keep_trajectory=True,
                )
            if (source / "inputs/seed.cell").exists():
                from cryoxplorer.generation.registry import prepare_generator

                seed_work = Path(tmp) / "seed"
                seed_work.mkdir(exist_ok=True)
                seed = prepare_generator(
                    spec.get("generator", "airss"), formula, (source / "inputs/seed.cell").read_bytes(), seed_work
                )
                output, _ = formula_paths(directory)
                output.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(seed, output / seed.name)
            counters = progress(directory)
            old_progress = source / formula / "progress.json"
            previous = json.loads(old_progress.read_text()) if old_progress.is_file() else {}
            state = previous.get("status", "STOPPED")
            if state not in {"DONE", "STOPPED", "FAILED"}:
                state = "STOPPED"
            checkpoint(directory, counters, state, "layout_migration_read_only")
            log = source / formula / "run.log"
            if log.is_file():
                if log.is_symlink():
                    raise ValueError("Source log cannot be a symlink")
                target = (
                    directory / "generation.log"
                    if spec["mode"] == "generate"
                    else formula_paths(directory)[1] / "ap.log"
                )
                shutil.copyfile(log, target)
        spec["output_dir"] = str(destination)
        header["config_hash"] = hashlib.sha256(canonical(spec).encode()).hexdigest()
        write_json(control / "run.json", header)
        for formula in formulas:
            if spec["mode"] != "generate":
                _, relaxation = formula_paths(control / formula)
                staged = stage / relaxation.relative_to(destination)
                saved = json.loads((staged / "run.json").read_text())
                saved.update(config=spec, control_run=str(destination / ".workflow" / run_id))
                write_json(staged / "run.json", saved)
        stage.rename(destination)
    return destination / ".workflow" / run_id


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    print(restore_layout(args.source, args.output_dir))


if __name__ == "__main__":
    main()
