#!/usr/bin/env python3
"""Opt-in real-resource comparison of standalone TCSP generation against the 3.1 baseline.

Run in the explicitly chosen environment; this script never imports original TCSP code.
Only the explicitly supplied resource directories are read. An existing output directory is refused.
"""

import argparse
import importlib.metadata
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from pymatgen.core import Structure
from pymatgen.io.cif import CifWriter

from cryoxplorer.generation.tcsp import TCSPGenerator, TCSPResources
from cryoxplorer.records import digest


def write_json(path, value):
    with path.open("x") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def similarity_matches(actual, expected):
    return (
        actual.keys() == expected.keys()
        and {key: value for key, value in actual.items() if key != "score"}
        == {key: value for key, value in expected.items() if key != "score"}
        and math.isfinite(actual["score"])
        and math.isfinite(expected["score"])
        and math.isclose(actual["score"], expected["score"], rel_tol=0, abs_tol=1e-12)
    )


def selection_matches(actual, expected):
    scored = {"ranked_formulas", "skipped_first_row"}
    return (
        actual.keys() == expected.keys()
        and all(actual[key] == expected[key] for key in actual.keys() - scored)
        and all(
            len(actual[key]) == len(expected[key])
            and all(similarity_matches(a, b) for a, b in zip(actual[key], expected[key]))
            for key in scored
        )
    )


def compare(args):
    root, baseline, output = (
        path.expanduser().resolve()
        for path in (
            args.resource_root,
            args.baseline,
            args.output_dir,
        )
    )
    project = Path(__file__).resolve().parents[2]
    if not output.is_relative_to(project) or output == project or output.is_relative_to(baseline):
        raise ValueError("Use a new project output directory outside the baseline")
    original = json.loads((baseline / "manifest.json").read_text())
    provenance = json.loads((baseline / "provenance.json").read_text())
    selection = json.loads((baseline / "selection.json").read_text())
    predictions = json.loads((baseline / "oxidation_predictions.json").read_text())
    for name, expected in original["artifacts_sha256"].items():
        if digest(baseline / name) != expected:
            raise ValueError(f"Baseline artifact hash mismatch: {name}")
    snapshots = {str(root / name): digest(root / name) for name in provenance["resource_sha256"]}
    if any(snapshots[str(root / name)] != value for name, value in provenance["resource_sha256"].items()):
        raise ValueError("Resources differ from 3.1 baseline; refusing misleading comparison")
    output.mkdir(parents=True, exist_ok=False)
    resources = TCSPResources(
        root / "data/data.csv",
        root / "data/mixed_data4",
        root / "data/matscholar-embedding.json",
        root / "BERTOS/trained_models/ICSD_CN",
        root / "BERTOS/tokenizer",
    )
    begin = time.monotonic()
    result = TCSPGenerator(resources).generate(provenance["input"]["formula"], topn=provenance["input"]["topn"])
    comparisons = []
    for index, item in enumerate(result["candidates"]):
        structure, metadata = item["structure"], item["metadata"]
        name = f"{metadata['candidate_order']:04d}_{metadata['template_id']}"
        cif = output / f"{name}.cif"
        with cif.open("x") as stream:
            stream.write(str(CifWriter(structure)))
        write_json(output / f"{name}.json", metadata)
        if index >= len(original["candidates"]):
            comparisons.append({"candidate": name, "all_passed": False, "error": "unexpected extra candidate"})
            continue
        expected = original["candidates"][index]
        source = baseline / expected["cif_path"]
        if digest(source) != expected["cif_sha256"]:
            raise ValueError(f"Baseline candidate hash mismatch: {source}")
        saved = Structure.from_file(source)
        count_matches = len(structure) == len(saved)
        lattice_delta = float(np.max(np.abs(structure.lattice.matrix - saved.lattice.matrix)))
        coordinate_delta = None
        if count_matches:
            delta = structure.frac_coords - saved.frac_coords
            coordinate_delta = float(np.max(np.abs(delta - np.rint(delta))))
        score_delta = abs(metadata["replacement_score"] - expected["replacement_score"])
        fields = (
            "candidate_order",
            "template_id",
            "template_formula",
            "template_sha256",
            "source_database",
            "replacement_pairs_as_returned",
            "applied_template_to_query_pairs",
            "composition",
            "atom_count",
            "spacegroup_before_relaxation",
            "oxidation_call_count_at_capture",
        )
        checks = {field: metadata[field] == expected[field] for field in fields}
        checks.update(
            {
                "lattice": lattice_delta <= 1e-8,
                "fractional_coordinates": coordinate_delta is not None and coordinate_delta <= 1e-8,
                "species": [str(site.specie) for site in structure] == [str(site.specie) for site in saved],
                "replacement_score": score_delta <= 1e-12,
                "template_similarity": similarity_matches(
                    metadata["template_similarity"], expected["template_similarity"]
                ),
            }
        )
        comparisons.append(
            {
                "candidate": name,
                "checks": checks,
                "all_passed": all(checks.values()),
                "max_lattice_delta_angstrom": lattice_delta,
                "max_fractional_delta_modulo_period": coordinate_delta,
                "replacement_score_delta": score_delta,
                "output_cif_sha256": digest(cif),
            }
        )
    checks = {
        "selection_matches": selection_matches(result["selection"], selection),
        "all_oxidation_calls_exactly_match": result["oxidation_predictions"] == predictions,
        "candidate_count": len(result["candidates"]) == len(original["candidates"]),
        "candidates": all(row["all_passed"] for row in comparisons),
        "original_sources_and_resources_unchanged": all(
            digest(Path(name)) == value for name, value in snapshots.items()
        ),
        "no_original_tcsp_or_chgnet_import": not any(name in sys.modules for name in ("BERTOS", "utils", "chgnet")),
    }
    write_json(output / "selection.json", result["selection"])
    write_json(output / "oxidation_predictions.json", result["oxidation_predictions"])
    packages = {
        name: importlib.metadata.version(name)
        for name in (
            "torch",
            "numpy",
            "pymatgen",
            "pandas",
            "transformers",
            "tokenizers",
            "safetensors",
            "huggingface-hub",
            "regex",
            "hf-xet",
        )
    }
    sources = [Path(__file__).resolve(), *sorted((project / "src/cryoxplorer/generation/tcsp").glob("*.py"))]
    summary = {
        "all_passed": all(checks.values()),
        "checks": checks,
        "candidates": comparisons,
        "candidate_count": len(result["candidates"]),
        "elapsed_seconds": time.monotonic() - begin,
        "python_executable": sys.executable,
        "python_version": sys.version,
        "packages": packages,
        "tolerances": {
            "lattice_angstrom": 1e-8,
            "fractional_coordinates": 1e-8,
            "replacement_score": 1e-12,
            "template_similarity": 1e-12,
            "selection_and_oxidation": "discrete fields and oxidation exact",
        },
        "diagnostics": {
            "selection_exactly_matches": result["selection"] == selection,
            "max_ranked_score_delta": max(
                (
                    abs(a["score"] - b["score"])
                    for a, b in zip(result["selection"]["ranked_formulas"], selection["ranked_formulas"])
                ),
                default=0,
            ),
        },
        "baseline": str(baseline),
        "baseline_manifest_sha256": digest(baseline / "manifest.json"),
        "resource_sha256": result["resource_sha256"],
        "source_sha256": {str(path.relative_to(project)): digest(path) for path in sources},
    }
    write_json(output / "comparison.json", summary)
    print(json.dumps({key: summary[key] for key in ("all_passed", "candidate_count", "checks", "elapsed_seconds")}))
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resource-root", required=True, type=Path)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    raise SystemExit(compare(parser.parse_args()))
