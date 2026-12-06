#!/usr/bin/env python3
"""Capture original TCSP main.py inputs to CHGNet without modifying TCSP or running relaxation.

Run with TCSP's existing Python environment. Outputs are exclusive: an existing destination is an error.
The original source is executed with line tracing, not copied or reimplemented. This is an analysis tool,
not a Generator implementation. See reports/modulu_spilit/tcsp-integration-analysis.md, section 10.
"""

import argparse
import ast
import csv
import hashlib
import importlib.metadata
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import time
import traceback
import types
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

RESOURCE_FILES = (
    "main.py",
    "utils.py",
    "find_similarformula/find_compositionX_new3.py",
    "BERTOS/bertos.py",
    "BERTOS/tokenizer/vocab.txt",
    "BERTOS/trained_models/ICSD_CN/config.json",
    "BERTOS/trained_models/ICSD_CN/pytorch_model.bin",
    "data/data.csv",
    "data/matscholar-embedding.json",
    "data/element_dissimilarity.pkl",
    "LICENSE",
    "BERTOS/LICENSE",
)


def sha256(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def write_json(path, data):
    with Path(path).open("x") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def locate_hooks(source):
    """Fail closed if the original constructor/capture/cleanup layout has changed."""
    tree = ast.parse(source)
    constructors = [
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "StructOptimizer"
    ]
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "get_relaxed_structure_and_energy"
    ]
    if len(constructors) != 1 or len(calls) != 1:
        raise ValueError("Unexpected TCSP main.py constructor/relaxation layout")
    constructor, capture = constructors[0], calls[0]
    loop = next(node for node in ast.walk(tree) if isinstance(node, ast.For) and capture in node.body)
    position = loop.body.index(capture)
    tail = loop.body[position:]
    if (
        [type(node) for node in tail] != [ast.Assign, ast.Assign, ast.Expr, ast.Assign, ast.Expr]
        or ast.unparse(tail[-1]) != "os.remove(temp_replaced_file)"
        or ast.unparse(capture.value) != "get_relaxed_structure_and_energy(replaced_structure)"
    ):
        raise ValueError("Unexpected TCSP main.py candidate tail; refusing to execute")
    next_statement = tree.body[tree.body.index(constructor) + 1]
    return {
        "constructor": constructor.lineno,
        "after_constructor": next_statement.lineno,
        "capture": capture.lineno,
        "cleanup": tail[-1].lineno,
    }


def forbid_chgnet():
    """No CHGNet import, model loading or optimizer construction is permitted."""
    package = types.ModuleType("chgnet")
    package.__path__ = []
    module = types.ModuleType("chgnet.model")

    class ForbiddenOptimizer:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("CHGNet is forbidden in the unrelaxed baseline")

    module.StructOptimizer = ForbiddenOptimizer
    package.model = module
    sys.modules.update({"chgnet": package, "chgnet.model": module})


def validate_structure(structure, template, saved, formula, pairs):
    """Observe only: never repair, reject, reorder or relax generated structures."""
    import numpy as np
    from pymatgen.core import Composition

    mapping = dict(pairs)
    expected_species = [mapping.get(str(site.specie), str(site.specie)) for site in template]
    species = [str(site.specie) for site in structure]
    distances = structure.distance_matrix.copy()
    np.fill_diagonal(distances, np.inf)
    coordinate_delta = None
    if len(template) == len(structure):
        delta = structure.frac_coords - template.frac_coords
        coordinate_delta = float(np.max(np.abs(delta - np.rint(delta))))
    roundtrip_delta = None
    if len(saved) == len(structure):
        delta = saved.frac_coords - structure.frac_coords
        roundtrip_delta = float(np.max(np.abs(delta - np.rint(delta))))
    checks = {
        "composition_matches_input": structure.composition.reduced_composition
        == Composition(formula).reduced_composition,
        "ordered_full_occupancy": bool(structure.is_ordered),
        "finite_lattice_and_coordinates": bool(
            np.isfinite(structure.lattice.matrix).all() and np.isfinite(structure.frac_coords).all()
        ),
        "positive_volume": bool(np.isfinite(structure.volume) and structure.volume > 0),
        "minimum_distance_at_least_0_5_angstrom": bool(structure.is_valid(tol=0.5)),
        "template_lattice_preserved": bool(
            np.allclose(structure.lattice.matrix, template.lattice.matrix, rtol=0, atol=1e-8)
        ),
        "template_fractional_coordinates_preserved": coordinate_delta is not None and coordinate_delta <= 1e-8,
        "template_site_species_match_applied_mapping": species == expected_species,
        "saved_cif_roundtrip_species": species == [str(site.specie) for site in saved],
        "saved_cif_roundtrip_lattice": bool(
            np.allclose(structure.lattice.matrix, saved.lattice.matrix, rtol=0, atol=1e-8)
        ),
        "saved_cif_roundtrip_fractional_coordinates": roundtrip_delta is not None and roundtrip_delta <= 1e-8,
    }
    return {
        "checks": checks,
        "all_passed": all(checks.values()),
        "minimum_distance_angstrom": float(np.min(distances)) if len(structure) > 1 else None,
        "template_max_fractional_delta_modulo_period": coordinate_delta,
        "saved_max_fractional_delta_modulo_period": roundtrip_delta,
        "volume_angstrom3": float(structure.volume),
    }


class Capture:
    def __init__(self, root, output, hooks):
        self.root, self.output, self.hooks = root, output, hooks
        self.main_filename = str(root / "main.py")
        self.bertos_filenames = {str(root / "BERTOS/bertos.py"), str(output / "work/BERTOS/bertos.py")}
        self.candidates = []
        self.oxidation_predictions = []
        self.selection = None
        self.constructor_skips = 0
        self.template_hashes = {}

    def trace(self, frame, event, arg):
        filename = frame.f_code.co_filename
        if filename == self.main_filename:
            if event == "line" and frame.f_lineno == self.hooks["constructor"]:
                self.record_selection(frame.f_locals)
                self.constructor_skips += 1
                frame.f_lineno = self.hooks["after_constructor"]
            elif event == "line" and frame.f_lineno == self.hooks["capture"]:
                self.capture(frame.f_locals)
                frame.f_lineno = self.hooks["cleanup"]
            return self.trace
        if filename in self.bertos_filenames and frame.f_code.co_name == "guess_os":
            if event == "return":
                self.oxidation_predictions.append(
                    {
                        "call_order": len(self.oxidation_predictions) + 1,
                        "formula": frame.f_locals["formula"],
                        "result": arg,
                    }
                )
            return self.trace
        return None

    def record_selection(self, scope):
        with Path("similar_formulas.csv").open() as stream:
            ranked = [
                {"rank": rank, "formula": row[0], "score": float(row[1])}
                for rank, row in enumerate(csv.reader(stream), 1)
            ]
        self.similarities = {row["formula"]: row for row in ranked}
        self.selection = {
            "anonymous_formula": scope["anonymFormula"],
            "matching_template_rows": len(scope["templateCandidates"]) - 1,
            "ranked_unique_formulas": len(ranked),
            "skipped_first_row": ranked[:1],
            "formulas_after_original_first_row_skip": scope["mostsimilarFormulas"],
            "valid_candidates_in_original_order": scope["validCandidates"],
            "top_templates": scope["top_templates"],
            "query_oxidation": scope["oxid1"],
            "ranked_formulas": ranked,
        }
        write_json(self.output / "selection.json", self.selection)

    def capture(self, scope):
        from pymatgen.core import Structure

        order = len(self.candidates) + 1
        template_id = str(scope["mp_id"])
        name = f"{order:04d}_{template_id}"
        relative = Path("candidates") / f"{name}.cif"
        raw = Path(scope["temp_replaced_file"])
        with (self.output / relative).open("xb") as stream:
            stream.write(raw.read_bytes())
        template_path = Path(scope["file"]).resolve()
        template = Structure.from_file(template_path)
        structure = scope["replaced_structure"]
        saved = Structure.from_file(self.output / relative)
        pairs = scope["switch_replacepairs"](scope["replacementDict"][0])
        template_hash = sha256(template_path)
        self.template_hashes[str(template_path)] = template_hash
        formula = scope["formulaT"]
        source = scope["df"]
        source = source.loc[(source["material_id"] == template_id) & (source["full_formula"] == formula)]
        item = {
            "candidate_order": order,
            "candidate_id": name,
            "cif_path": str(relative),
            "cif_sha256": sha256(self.output / relative),
            "template_id": template_id,
            "template_formula": formula,
            "template_path": str(template_path),
            "template_sha256": template_hash,
            "source_database": source["source_database"].tolist(),
            "replacement_pairs_as_returned": [list(pair) for pair in scope["replacementDict"][0]],
            "applied_template_to_query_pairs": [list(pair) for pair in pairs],
            "replacement_score": float(scope["score"]),
            "template_similarity": self.similarities[formula],
            "spacegroup_before_relaxation": int(scope["spacegroup_number"]),
            "composition": structure.composition.as_dict(),
            "atom_count": len(structure),
            "lattice_matrix_angstrom": structure.lattice.matrix.tolist(),
            "fractional_coordinates": structure.frac_coords.tolist(),
            "site_species": [str(s.specie) for s in structure],
            "oxidation_call_count_at_capture": len(self.oxidation_predictions),
            "validation": validate_structure(structure, template, saved, scope["formula"], pairs),
        }
        write_json(self.output / "candidates" / f"{name}.json", item)
        self.candidates.append(item)
        print(f"Captured {order}: {template_id}, {formula}, score={item['replacement_score']}", flush=True)


def compare_reference(candidates, reference):
    pattern = re.compile(r"^([^_]+)_([^_]+)_sg(\d+)_(.+)_(mp-\d+)\.cif$")
    results, unmatched = [], []
    for path in sorted(reference.glob("*.cif")):
        match = pattern.match(path.name)
        if match is None:
            unmatched.append(path.name)
            continue
        score, energy, group, formula, template_id = match.groups()
        results.append(
            {
                "path": str(path),
                "sha256": sha256(path),
                "template_id": template_id,
                "template_formula": formula,
                "rounded_replacement_score": float(score),
                "filename_energy_not_recomputed": float(energy),
                "filename_spacegroup": int(group),
            }
        )
    actual = Counter((item["template_id"], item["template_formula"]) for item in candidates)
    expected = Counter((item["template_id"], item["template_formula"]) for item in results)
    scores_match = all(
        any(
            item["template_id"] == row["template_id"]
            and item["template_formula"] == row["template_formula"]
            and float(f"{item['replacement_score']:.3f}") == row["rounded_replacement_score"]
            and item["spacegroup_before_relaxation"] == row["filename_spacegroup"]
            for item in candidates
        )
        for row in results
    )
    return {
        "reference_directory": str(reference),
        "reference_count": len(results),
        "candidate_count": len(candidates),
        "unparsed_reference_files": unmatched,
        "template_id_formula_multiset_matches": actual == expected,
        "rounded_scores_and_spacegroups_match_filenames": scores_match,
        "all_passed": bool(results) and not unmatched and actual == expected and scores_match,
        "reference_results": results,
        "limitation": "Reference CIFs are already relaxed; their coordinates/energy are not unrelaxed truth.",
    }


def run(args):
    root = args.tcsp_root.expanduser().resolve()
    reference = args.reference_dir.expanduser().resolve()
    output = args.output_dir.expanduser().resolve()
    project = Path(__file__).resolve().parents[2]
    if not output.is_relative_to(project) or output == project or output.is_relative_to(root):
        raise ValueError("Output must be a new directory inside the project and outside TCSP")
    # The original shell command interpolates this value. Accept chemical formula characters only.
    if not re.fullmatch(r"[A-Za-z0-9().]+", args.formula) or args.topn < 1:
        raise ValueError("Invalid formula or topn")
    hooks = locate_hooks((root / "main.py").read_text())
    resource_paths = list(RESOURCE_FILES)
    for directory in ("BERTOS/tokenizer", "BERTOS/trained_models/ICSD_CN"):
        resource_paths.extend(str(path.relative_to(root)) for path in (root / directory).iterdir() if path.is_file())
    resource_paths = list(dict.fromkeys(resource_paths))
    before = {name: sha256(root / name) for name in resource_paths}
    reference_before = {str(path): sha256(path) for path in sorted(reference.glob("*.cif"))}
    if not reference_before:
        raise ValueError("No existing reference CIFs found")
    original_sidecars = {
        name: sha256(root / name) if (root / name).exists() else None
        for name in ("templateCandidates.csv", "similar_formulas.csv")
    }
    commit = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    status = subprocess.check_output(["git", "-C", str(root), "status", "--porcelain"], text=True)
    versions = {}
    for package in ("torch", "transformers", "tokenizers", "safetensors", "numpy", "pandas", "pymatgen", "chgnet"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = None
    output.mkdir(parents=True, exist_ok=False)
    args.created_output = True
    work = output / "work"
    work.mkdir()
    (output / "candidates").mkdir()
    # Only read-only inputs are linked. The similarity script needs a real local cwd: a directory
    # symlink would make its ../similar_formulas.csv resolve back into the original TCSP tree.
    for name in ("data", "BERTOS", "utils.py"):
        (work / name).symlink_to(root / name)
    (work / "find_similarformula").mkdir()
    similarity = "find_similarformula/find_compositionX_new3.py"
    shutil.copyfile(root / similarity, work / similarity)
    os.environ.update(
        {
            "PYTHONDONTWRITEBYTECODE": "1",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "TOKENIZERS_PARALLELISM": "false",
            "OMP_NUM_THREADS": str(args.threads),
            "MKL_NUM_THREADS": str(args.threads),
            "OPENBLAS_NUM_THREADS": str(args.threads),
            "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", ""),
        }
    )
    os.environ["HF_HOME"] = str(work / ".huggingface")
    sys.dont_write_bytecode = True
    provenance = {
        "schema_version": 1,
        "stage": "3.1",
        "started_at": datetime.now(UTC).isoformat(),
        "input": {
            "formula": args.formula,
            "topn": args.topn,
            "tcsp_root": str(root),
            "reference_directory": str(reference),
            "threads": args.threads,
        },
        "python_executable": sys.executable,
        "python_version": sys.version,
        "packages": versions,
        "tcsp_git_commit": commit,
        "tcsp_git_status_before": status,
        "resource_sha256": before,
        "script_path": str(Path(__file__).resolve()),
        "script_sha256": sha256(__file__),
        "argv": sys.argv[:],
        "trace_hooks": hooks,
        "method": "Execute unchanged main.py; line-jump over unused optimizer initialization and from "
        "pre-relaxation capture to original temp-file cleanup. No algorithm fixes or BERTOS cache.",
        "runtime_environment": {
            key: os.environ[key]
            for key in (
                "OMP_NUM_THREADS",
                "MKL_NUM_THREADS",
                "OPENBLAS_NUM_THREADS",
                "HF_HUB_OFFLINE",
                "TRANSFORMERS_OFFLINE",
            )
        },
    }
    write_json(output / "provenance.json", provenance)
    capture = Capture(root, output, hooks)
    forbid_chgnet()
    old_cwd, old_argv, old_path = Path.cwd(), sys.argv[:], sys.path[:]
    begin = time.monotonic()
    try:
        os.chdir(work)
        sys.path.insert(0, str(work))
        sys.argv = [
            str(root / "main.py"),
            "--input",
            args.formula,
            "--topn",
            str(args.topn),
            "--outputdir",
            "original-output",
        ]
        sys.settrace(capture.trace)
        runpy.run_path(str(root / "main.py"), run_name="__main__")
    finally:
        sys.settrace(None)
        os.chdir(old_cwd)
        sys.argv, sys.path[:] = old_argv, old_path
    comparison = compare_reference(capture.candidates, reference)
    unchanged = (
        before == {name: sha256(root / name) for name in before}
        and reference_before == {str(path): sha256(path) for path in sorted(reference.glob("*.cif"))}
        and original_sidecars
        == {name: sha256(root / name) if (root / name).exists() else None for name in original_sidecars}
        and all(sha256(path) == expected for path, expected in capture.template_hashes.items())
    )
    files = [
        output / "selection.json",
        work / "templateCandidates.csv",
        work / "similar_formulas.csv",
        work / similarity,
    ]
    passed = (
        bool(capture.candidates)
        and capture.constructor_skips == 1
        and unchanged
        and comparison["all_passed"]
        and all(item["validation"]["all_passed"] for item in capture.candidates)
    )
    write_json(output / "oxidation_predictions.json", capture.oxidation_predictions)
    manifest = {
        "status": "passed" if passed else "validation_failed",
        "candidate_count": len(capture.candidates),
        "elapsed_seconds": time.monotonic() - begin,
        "chgnet_optimizer_constructions": 0,
        "skipped_unused_optimizer_initializations": capture.constructor_skips,
        "resources_references_templates_and_original_csv_unchanged": unchanged,
        "reference_comparison": comparison,
        "candidates": capture.candidates,
        "artifacts_sha256": {str(path.relative_to(output)): sha256(path) for path in files},
        "limitations": [
            "Only this formula/topn and original normal oxidation-state path were exercised.",
            "Reference generation order is unavailable; compare source multisets, not file sort order.",
            "No relaxation, energy validation, CELL conversion or Generator integration was performed.",
        ],
    }
    write_json(output / "manifest.json", manifest)
    print(json.dumps({key: manifest[key] for key in ("status", "candidate_count", "elapsed_seconds")}), flush=True)
    return 0 if passed else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tcsp-root", type=Path, required=True)
    parser.add_argument("--formula", default="SrTiO3")
    parser.add_argument("--topn", type=int, default=1)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--reference-dir", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=1)
    args = parser.parse_args()
    if args.threads < 1:
        parser.error("threads must be positive")
    try:
        return run(args)
    except BaseException as error:
        output = args.output_dir.expanduser().resolve()
        if getattr(args, "created_output", False) and not (output / "manifest.json").exists():
            failure = output / "failure.json"
            if not failure.exists():
                write_json(failure, {"status": "failed", "error": repr(error), "traceback": traceback.format_exc()})
        raise


if __name__ == "__main__":
    raise SystemExit(main())
