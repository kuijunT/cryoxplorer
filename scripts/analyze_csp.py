"""Offline, read-only CSP evaluation of explicitly selected committed workflow runs.

Run with the project's scientific Python environment. See --help and the generated manifest.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.metadata
import json
import os
import sys
import warnings
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import numpy as np
from ase.io import read
from pymatgen.core import Composition
from pymatgen.io.ase import AseAtomsAdaptor
from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

from cryoxplorer.datasets.schema import normalize_formula
from cryoxplorer.evaluation.matching import StructureMatchConfig, load_structure, match_structures
from cryoxplorer.records import SCHEMA, candidate_records, digest, parse_res, read_run

LEVELS = ("L1", "L3", "L5", "L8")
CONFIGS = {
    "strict": StructureMatchConfig(ltol=0.1, stol=0.2, angle_tolerance=3),
    "default": StructureMatchConfig(),
    "loose": StructureMatchConfig(ltol=0.3, stol=0.5, angle_tolerance=10),
}


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def write_csv(path, rows):
    rows = list(rows)
    fields = list(dict.fromkeys(key for row in rows for key in row)) or ["message"]
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def read_candidate(path):
    if path.suffix == ".cell":
        # Tolerance 3 disables CASTEP keyword discovery/execution; only the offline ASE parser is used.
        atoms = read(path, format="castep-cell", calculator_args={"keyword_tolerance": 3})
        return AseAtomsAdaptor.get_structure(atoms)
    return load_structure(path)


def features(structure, reference_vpa=None):
    lengths = structure.lattice.abc
    row = {
        "n_atoms": len(structure),
        "n_elements": len(structure.composition),
        "volume_per_atom": structure.volume / len(structure),
        "a": lengths[0],
        "b": lengths[1],
        "c": lengths[2],
        "alpha": structure.lattice.alpha,
        "beta": structure.lattice.beta,
        "gamma": structure.lattice.gamma,
        "axis_ratio": max(lengths) / min(lengths),
    }
    if reference_vpa:
        row["volume_ratio"] = row["volume_per_atom"] / reference_vpa
    if not np.isfinite(structure.lattice.matrix).all() or not np.isfinite(structure.frac_coords).all():
        raise ValueError("nonfinite lattice/coordinates")
    if structure.volume <= 0 or not len(structure) or not structure.is_ordered:
        raise ValueError("empty, disordered or singular structure")
    distances = structure.distance_matrix
    np.fill_diagonal(distances, np.inf)
    row["min_distance"] = min(float(distances.min()), min(lengths))
    for tolerance, suffix in ((0.01, "001"), (0.1, "010")):
        try:
            analyzer = SpacegroupAnalyzer(structure, symprec=tolerance, angle_tolerance=5)
            row[f"spacegroup_{suffix}"] = analyzer.get_space_group_number()
            if suffix == "001":
                row["crystal_system"] = analyzer.get_crystal_system()
                row["inequivalent_sites"] = len(analyzer.get_symmetrized_structure().equivalent_indices)
        except Exception as error:
            row[f"symmetry_error_{suffix}"] = f"{type(error).__name__}: {error}"
    return row


def evaluate(reference, candidate, configs=CONFIGS):
    """Use fit's maximum-site criterion; keep matcher errors distinct from negative comparisons."""
    result = {}
    if reference.composition.reduced_composition != candidate.composition.reduced_composition:
        return {**{f"match_{name}": False for name in configs}, "match_reason": "composition_mismatch"}
    for name, config in configs.items():
        try:
            result[f"match_{name}"] = bool(config.matcher().fit(reference, candidate))
            if name == "default" and result[f"match_{name}"]:
                _, rms, maximum, _ = match_structures(reference, candidate, config)
                result.update(rms_normalized=rms, max_distance_normalized=maximum)
        except Exception as error:
            result[f"match_error_{name}"] = f"{type(error).__name__}: {error}"
    return result


def verify_record(record, output, run_id, backend):
    """Validate artifacts without repeatedly parsing multi-MB run manifests for each path.

    Uses the same expected paths, hashes and RES envelope checks as records.validate_commit.
    read_run is called once per task, and candidate_records verifies commit filenames.
    """
    status, candidate_id = record["status"], record["candidate_id"]
    if record["schema_version"] != SCHEMA or status not in {
        "CONVERGED",
        "NONCONVERGED",
        "INVALID",
        "GENERATED",
        "GENERATION_FAILED",
    }:
        raise ValueError("invalid candidate schema/status")
    relaxation = Path("relax") / backend / run_id
    result_dir = relaxation / "fail" if status in {"INVALID", "NONCONVERGED"} else relaxation
    expected = {
        "input": Path("generation") / f"{candidate_id}.cell",
        "result": result_dir / f"{candidate_id}.res",
        "failed_input": relaxation / "fail" / f"{candidate_id}.cell",
        "extxyz": result_dir / f"{candidate_id}.extxyz",
        "traj": result_dir / f"{candidate_id}.traj",
    }
    if status != "GENERATION_FAILED" and "input_sha256" not in record:
        raise ValueError("missing input hashes")
    for key, relative in expected.items():
        if key + "_sha256" not in record:
            continue
        path = output / relative
        if record.get(key + "_path") != relative.as_posix():
            raise ValueError(f"unexpected {key} path")
        if any(p.is_symlink() for p in (path, *path.parents)):
            raise ValueError("symlink artifact")
        if digest(path) != record[key + "_sha256"]:
            raise ValueError(f"{key} hash mismatch: {path}")
    if status in {"CONVERGED", "NONCONVERGED"}:
        if "result_sha256" not in record:
            raise ValueError("missing result hash")
        parsed = parse_res(output / record["result_path"], candidate_id)
        if parsed["converged"] != (status == "CONVERGED") or any(
            parsed[k] != record.get(k) for k in ("energy_ev", "atom_count", "composition")
        ):
            raise ValueError("RES metadata/status mismatch")


def analyze_task(task):
    warnings.simplefilter("ignore", UserWarning)
    warnings.simplefilter("ignore", DeprecationWarning)
    level, metadata, run_path, destination = task
    run_path, destination = Path(run_path), Path(destination)
    formula = normalize_formula(metadata["formula"])
    stem = f"{level}-{formula}"
    manifest = read_run(run_path)
    output = Path(manifest["spec"]["output_dir"]) / formula
    rows, issues = [], []
    reference_path = Path(metadata["reference_cif"])
    summary = {
        **metadata,
        "formula": formula,
        "original_formula": metadata["formula"],
        "level": level,
        "run_id": manifest["run_id"],
        "control_run": str(run_path),
        "output": str(output),
        "reference_sha256": digest(reference_path) if reference_path.is_file() else "",
    }
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", UserWarning)
            reference = load_structure(reference_path)
        summary["reference_warnings"] = "; ".join(str(w.message) for w in caught)
        reference.remove_oxidation_states()
        if reference.composition.reduced_composition != Composition(formula).reduced_composition:
            raise ValueError("reference/formula composition mismatch")
        reference_features = features(reference)
        summary.update({f"ref_{k}": v for k, v in reference_features.items()})
    except Exception as error:
        reference = None
        issues.append({"level": level, "formula": formula, "stage": "reference", "error": str(error)})
    records = candidate_records(run_path / formula, verify=False) if formula in manifest["spec"]["formulas"] else []
    summary["records"] = len(records)
    summary["record_set_sha256"] = hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()
    summary["generation_files"] = len(list((output / "generation").glob("*.cell")))
    summary["uncommitted_inputs"] = summary["generation_files"] - sum("input_path" in r for r in records)
    summary["other_relax_runs"] = ";".join(
        sorted(
            p.name
            for p in (output / "relax/symmetrix").glob("*")
            if p.is_dir() and not p.name.startswith(".") and p.name != manifest["run_id"]
        )
    )
    if summary["uncommitted_inputs"]:
        issues.append(
            {
                "level": level,
                "formula": formula,
                "stage": "inventory",
                "error": f"{summary['uncommitted_inputs']} uncommitted input files excluded",
            }
        )
    for record in records:
        common = {
            "level": level,
            "formula": formula,
            "candidate_id": record["candidate_id"],
            "attempt": record["attempt"],
            "status": record["status"],
            "record_reason": record.get("reason", ""),
        }
        try:
            verify_record(record, output, manifest["run_id"], manifest["spec"]["relaxation"]["backend"])
        except Exception as error:
            issues.append({**common, "stage": "integrity", "error": f"{type(error).__name__}: {error}"})
            rows.append({**common, "stage": "generated", "evaluation": "integrity_error"})
            rows.append({**common, "stage": "relaxed", "evaluation": "integrity_error"})
            continue
        for stage, key in (("generated", "input"), ("relaxed", "result")):
            row = {
                **common,
                "stage": stage,
                "path": str(output / record[key + "_path"]) if key + "_path" in record else "",
            }
            if not row["path"]:
                row["evaluation"] = "missing_structure"
                issues.append({**common, "stage": stage, "error": "no committed structure path"})
                rows.append(row)
                continue
            try:
                structure = read_candidate(Path(row["path"]))
                structure.remove_oxidation_states()
                row.update(features(structure, summary.get("ref_volume_per_atom")))
                if stage == "relaxed" and "energy_ev" in record:
                    row["enthalpy_per_atom_ev"] = record["energy_ev"] / len(structure)
                if reference is None:
                    row["evaluation"] = "reference_error"
                else:
                    row.update(evaluate(reference, structure))
                    row["evaluation"] = "match_error" if "match_error_default" in row else "evaluated"
                    for name in CONFIGS:
                        if f"match_error_{name}" in row:
                            issues.append(
                                {**common, "stage": stage, "error": row[f"match_error_{name}"], "preset": name}
                            )
                for k, value in row.items():
                    if k.startswith("symmetry_error"):
                        issues.append({**common, "stage": stage, "error": value, "feature": k})
            except Exception as error:
                row["evaluation"] = "parse_error"
                issues.append({**common, "stage": stage, "error": f"{type(error).__name__}: {error}"})
            rows.append(row)
    summary.update({f"status_{k}": v for k, v in Counter(r["status"] for r in records).items()})
    write_csv(destination / "shards" / f"{stem}.csv.gz", rows)
    write_json(destination / "shards" / f"{stem}.json", {"summary": summary, "issues": issues})
    return level, formula, len(records), len(issues)


def prepare(root, destination, levels):
    tasks, sources = [], []
    for level in levels:
        run_path = root / "data/imported_runs" / f"{level}_1000"
        manifest = read_run(run_path)
        csv_path = root / "data/benchmark/CSPbenchmark/csv" / f"{level}.csv"
        with csv_path.open(encoding="utf-8-sig", newline="") as handle:
            metadata = list(csv.DictReader(handle))
        if len({normalize_formula(r["formula"]) for r in metadata}) != len(metadata):
            raise ValueError(f"duplicate formulas in {csv_path}")
        metadata_formulas = {normalize_formula(r["formula"]) for r in metadata}
        if set(manifest["spec"]["formulas"]) - metadata_formulas:
            raise ValueError(f"run formulas absent from {csv_path}")
        sources.append(
            {
                "level": level,
                "run_path": str(run_path),
                "run_id": manifest["run_id"],
                "run_sha256": digest(run_path / "run.json"),
                "csv_path": str(csv_path),
                "csv_sha256": digest(csv_path),
                "spec_config_hash": manifest["config_hash"],
                "relaxation": manifest["spec"]["relaxation"],
                "imported": manifest.get("imported", False),
                "model_hashes": manifest["spec"].get("model_hashes"),
                "formulas": manifest["spec"]["formulas"],
                "extra_formula_directories": sorted(
                    p.name
                    for p in (root / "data/csp_csv" / f"{level}_1000").iterdir()
                    if p.is_dir() and not p.name.startswith(".") and p.name not in metadata_formulas
                ),
            }
        )
        tasks.extend((level, row, str(run_path), str(destination)) for row in metadata)
    return tasks, sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, default=Path("reports/csp-analysis-20261102"))
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--levels", nargs="+", choices=LEVELS, default=list(LEVELS))
    parser.add_argument("--limit-tasks", type=int, help="Smoke evaluation only; the manifest records the limit")
    args = parser.parse_args()
    root, destination = args.root.resolve(), args.output.resolve()
    if destination.is_relative_to(root / "data"):
        parser.error("output must be outside raw data")
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "shards").mkdir(exist_ok=True)
    tasks, sources = prepare(root, destination, args.levels)
    if args.limit_tasks:
        tasks = tasks[: args.limit_tasks]
    manifest = {
        "created_at_utc": datetime.now(UTC).isoformat(),
        "command": sys.argv,
        "sources": sources,
        "task_count": len(tasks),
        "limit_tasks": args.limit_tasks,
        "code_sha256": digest(Path(__file__)),
        "configurations": {k: asdict(v) for k, v in CONFIGS.items()},
        "primary_criterion": "StructureMatcher.fit: maximum normalized site displacement < stol",
        "symprec_angstrom": [0.01, 0.1],
        "symmetry_angle_tolerance_degrees": 5,
        "versions": {
            name: importlib.metadata.version(name)
            for name in ("pymatgen", "ase", "numpy", "pandas", "scipy", "matplotlib", "spglib")
        },
    }
    # Refuse to mix previous output with changed code, metadata or run selection.
    manifest_path = destination / "manifest.json"
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text())
        for key in ("sources", "code_sha256", "configurations", "task_count", "limit_tasks"):
            if previous[key] != manifest[key]:
                raise ValueError(f"Output provenance differs ({key}); choose a new output directory")
    else:
        write_json(manifest_path, manifest)
    pending = [
        t for t in tasks if not (destination / "shards" / f"{t[0]}-{normalize_formula(t[1]['formula'])}.json").is_file()
    ]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(analyze_task, task) for task in pending]
        for i, future in enumerate(as_completed(futures), 1):
            print(f"{i}/{len(pending)} {future.result()}", flush=True)
    summaries, issues = [], []
    for level, metadata, _, _ in tasks:
        result = json.loads(
            (destination / "shards" / f"{level}-{normalize_formula(metadata['formula'])}.json").read_text()
        )
        summaries.append(result["summary"])
        issues.extend(result["issues"])
    write_csv(destination / "tasks_inventory.csv", summaries)
    write_csv(destination / "issues.csv", issues)
    write_json(
        destination / "completion.json",
        {"tasks": len(tasks), "issues": len(issues), "completed_at_utc": datetime.now(UTC).isoformat()},
    )
    print(f"Complete: {len(tasks)} tasks; {len(issues)} issues; {destination}")


if __name__ == "__main__":
    main()
