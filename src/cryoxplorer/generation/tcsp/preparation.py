"""Workflow preparation adapter; TCSP's scientific generation and export stay unchanged."""

from cryoxplorer.generation.tcsp.config import normalize_config
from cryoxplorer.generation.tcsp.config import tcsp_resource_paths as resource_paths

# Adapter protocol surface consumed by cryoxplorer.generation.registry.
__all__ = ["normalize_config", "prepare", "resource_files", "resource_hashes"]


def resource_files(config):
    paths = resource_paths(config)
    files = [paths["database"], paths["embeddings"]]
    for key in ("model_dir", "tokenizer_dir"):
        files.extend(p for p in sorted(paths[key].iterdir()) if p.is_file())
    return files


def resource_hashes(config):
    from cryoxplorer.generation.registry import hash_resource_files

    return hash_resource_files(resource_files(config))


def prepare(formula, template, workdir, config, num_structures=None):
    from cryoxplorer.generation.tcsp import TCSPGenerator, TCSPResources, export_candidates

    result = TCSPGenerator(TCSPResources(**resource_paths(config))).generate(
        formula,
        topn=config["topn"],
        allow_oxidation_fallback=config.get("allow_oxidation_fallback", True),
        target_space_group=config.get("target_space_group"),
    )
    excluded = result.get("selection", {}).get("excluded_space_groups", 0)
    candidates = result["candidates"] if num_structures is None else result["candidates"][:num_structures]
    cells = export_candidates(candidates, workdir / "candidates", save_metadata=config["save_metadata"])
    return {
        "kind": "candidates",
        "cells": cells,
        "resource_sha256": result["resource_sha256"],
        "candidate_errors": result.get("candidate_errors", []),
        "generated_count": len(result["candidates"]) + excluded,
        **({"excluded_space_groups": excluded} if "target_space_group" in config else {}),
    }
