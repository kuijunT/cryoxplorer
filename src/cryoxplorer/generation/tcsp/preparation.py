"""Workflow preparation adapter; TCSP's scientific generation and export stay unchanged."""

from cryoxplorer.config.generators import tcsp_resource_paths as resource_paths
from cryoxplorer.records import digest


def resource_hashes(config):
    paths = resource_paths(config)
    files = [paths["database"], paths["embeddings"]]
    for key in ("model_dir", "tokenizer_dir"):
        files.extend(p for p in sorted(paths[key].iterdir()) if p.is_file())
    return {str(path): digest(path) for path in files}


def prepare(formula, template, workdir, config, num_structures=None):
    from cryoxplorer.generation.tcsp import TCSPGenerator, TCSPResources, export_candidates

    result = TCSPGenerator(TCSPResources(**resource_paths(config))).generate(formula, topn=config["topn"])
    candidates = result["candidates"] if num_structures is None else result["candidates"][:num_structures]
    cells = export_candidates(candidates, workdir / "candidates", save_metadata=config["save_metadata"])
    return {"kind": "candidates", "cells": cells, "resource_sha256": result["resource_sha256"],
            "candidate_errors": result.get("candidate_errors", []),
            "generated_count": len(result["candidates"])}
