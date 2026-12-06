"""Copy explicitly selected historical results into a read-only workflow without recalculation."""

import argparse
import hashlib
import json
import shutil
import tempfile
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from uuid import uuid4

from cryoxplorer.records import (
    SCHEMA,
    canonical,
    checkpoint,
    commit_candidate,
    component,
    digest,
    now,
    parse_res,
    progress,
    write_json,
)


def import_legacy(source: Path, destination: Path, formula: str, result_dir: Path) -> Path:
    """Preserve the original single-formula API."""
    from cryoxplorer.datasets.schema import normalize_formula

    formula = normalize_formula(formula)
    return _import_selected([(formula, Path(source), Path(result_dir))], Path(destination), "symmetrix")


def import_legacy_level(source_root: Path, destination: Path, run_map: dict[str, str], backend="symmetrix") -> Path:
    """A formula-to-run-ID map selects one historical run per formula, never by directory mtime."""
    from cryoxplorer.datasets.schema import normalize_formula

    component(backend)
    if not run_map:
        raise ValueError("An explicit nonempty formula-to-run-ID map is required")
    source_root = Path(source_root).resolve()
    selected = []
    for original, run_id in sorted(run_map.items()):
        component(original)
        component(run_id)
        selected.append(
            (
                normalize_formula(original),
                source_root / original / "generation",
                source_root / original / "relax" / backend / run_id,
            )
        )
    return _import_selected(selected, Path(destination), backend)


def _import_selected(selected, destination: Path, backend: str) -> Path:
    destination = destination.expanduser().absolute()
    if any(p.is_symlink() for p in (destination, *destination.parents)):
        raise ValueError("Import destination cannot contain symlinks")
    if destination.exists():
        raise FileExistsError(destination)
    inputs = []
    sources = {}
    for formula, source, result_dir in selected:
        source, result_dir = source.resolve(), result_dir.resolve()
        if destination.is_relative_to(source) or destination.is_relative_to(result_dir):
            raise ValueError("Import destination must be outside historical source directories")
        if formula in sources:
            raise ValueError(f"Duplicate normalized formula: {formula}")
        candidates = sorted(p for p in source.glob("*.cell") if not p.name.endswith("-orig.cell"))
        if not candidates or any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in candidates):
            raise ValueError(f"Legacy import requires a nonempty initial candidate library: {source}")
        summary_path = result_dir / "summary.json"
        summary = json.loads(summary_path.read_text()) if summary_path.exists() else None
        if summary is not None and summary.get("status") not in {"COMPLETE", "DONE"}:
            raise ValueError(f"Historical run is not complete: {result_dir}")
        ids = {p.stem for p in candidates}
        failed = set(summary.get("failed_candidate_ids", [])) if summary else set()
        if failed - ids:
            raise ValueError(f"Failed candidate IDs are absent from the source library: {formula}")
        sources[formula] = {"generation": str(source), "results": str(result_dir), "run_id": result_dir.name}
        inputs.append((formula, candidates, result_dir, summary, failed))
    spec = {
        "mode": "import",
        "formulas": list(sources),
        "legacy_sources": sources,
        "relaxation": {"backend": backend},
        "model_provenance": "historical per-formula metadata preserved in inputs/legacy; not re-inferred",
    }
    header = {
        "schema_version": SCHEMA,
        "kind": "workflow",
        "run_id": uuid4().hex,
        "imported": True,
        "created_at": now(),
        "spec": spec,
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".import-", dir=destination.parent) as temporary:
        stage = Path(temporary) / "run"
        spec["output_dir"] = str(stage / "structures")
        header["config_hash"] = hashlib.sha256(canonical(spec).encode()).hexdigest()
        write_json(stage / "run.json", header)
        tasks = [(stage, len(inputs), item) for item in inputs]
        if len(tasks) == 1:
            _import_formula(tasks[0])
        else:
            # Independent copy/validation workers avoid serial Python metadata parsing.
            with ProcessPoolExecutor(max_workers=min(4, len(tasks)), mp_context=get_context("spawn")) as pool:
                list(pool.map(_import_formula, tasks))
        # Relative artifact paths remain valid after atomic publication of the complete level.
        spec["output_dir"] = str(destination / "structures")
        header["config_hash"] = hashlib.sha256(canonical(spec).encode()).hexdigest()
        write_json(stage / "run.json", header)
        for formula in sources:
            relaxation = stage / "structures" / formula / "relax" / backend / header["run_id"] / "run.json"
            saved = json.loads(relaxation.read_text())
            saved.update(config=spec, control_run=str(destination))
            write_json(relaxation, saved)
        stage.rename(destination)
    return destination


def _import_formula(task):
    from pymatgen.core import Composition

    stage, total_formulas, item = task
    formula, candidates, result_dir, summary, failed = item
    for name in ("run.json", "summary.json"):
        path = result_dir / name
        if path.is_file():
            target = stage / "inputs/legacy" / formula / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    composition = Composition(formula).reduced_composition
    for index, raw in enumerate(candidates, 1):
        result = result_dir / f"{raw.stem}.res"
        if not result.is_file():
            result = result_dir / "fail" / f"{raw.stem}.res"
        metadata = {
            "native_id": raw.stem,
            "legacy_candidate_id": raw.stem,
            "legacy_input": str(raw),
            "legacy_result_dir": str(result_dir),
            "legacy_input_sha256": digest(raw),
            "reason": "historical_input",
        }
        if result.is_file():
            metadata.update(legacy_result=str(result), legacy_result_sha256=digest(result))
        failed_result = None
        try:
            parsed = parse_res(result, raw.stem)
            if Composition(parsed["composition"]).reduced_composition != composition:
                raise ValueError("Legacy candidate composition disagrees with formula")
        except (OSError, ValueError, IndexError) as error:
            failed_result = result if result.is_file() else None
            status = "INVALID" if raw.stem in failed else "GENERATED"
            metadata["reason"] = str(error)
            result = None
        else:
            status = "CONVERGED" if parsed["converged"] else "NONCONVERGED"
            if status == "CONVERGED" and raw.stem in failed:
                raise ValueError(f"Historical failure list disagrees with converged result: {result}")
        record = commit_candidate(
            stage / formula,
            index,
            status,
            raw=raw,
            result=result,
            failed_result=failed_result if status == "INVALID" else None,
            metadata=metadata,
        )
        if record["input_sha256"] != metadata["legacy_input_sha256"]:
            raise ValueError(f"Imported input differs from source: {raw}")
        if "result_sha256" in record and record["result_sha256"] != metadata["legacy_result_sha256"]:
            raise ValueError(f"Imported result differs from source: {metadata['legacy_result']}")
    counters = progress(stage / formula)
    if summary is not None:
        expected = (summary["input_count"], summary["converged_count"], summary["failed_count"])
        actual = (counters["attempted"], counters["converged"], counters["failed"])
        if expected != actual:
            raise ValueError(f"Historical/imported counts disagree for {formula}: {expected} != {actual}")
    checkpoint(stage / formula, counters, "DONE", "historical_import")
    if total_formulas > 1:
        print(
            f"{formula}: imported={counters['attempted']} converged={counters['converged']} "
            f"failed={counters['failed']}",
            flush=True,
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generation", type=Path, help="Single-formula candidate directory")
    mode.add_argument("--source-root", type=Path, help="Historical level root; requires --run-map")
    parser.add_argument("--results", type=Path)
    parser.add_argument("--formula")
    parser.add_argument("--run-map", type=Path, help="JSON mapping of source formula directory names to run IDs")
    parser.add_argument("--backend", default="symmetrix")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.source_root is not None:
        if args.run_map is None or args.results is not None or args.formula is not None:
            parser.error("--source-root requires --run-map and excludes --results/--formula")
        result = import_legacy_level(args.source_root, args.output, json.loads(args.run_map.read_text()), args.backend)
    else:
        if args.results is None or args.formula is None or args.run_map is not None or args.backend != "symmetrix":
            parser.error("--generation requires --results and --formula, using backend symmetrix")
        result = import_legacy(args.generation, args.output, args.formula, args.results)
    print(result)


if __name__ == "__main__":
    main()
