"""Test-only fixed-composition adapter. Never registered in the shipped registry."""

import json
import os
from pathlib import Path


def normalize_config(data, path, runtime_options):
    if runtime_options or set(data) - {"resource_file", "candidate_count"}:
        raise ValueError("Fake Generator does not accept topn or unknown settings")
    count = data.get("candidate_count", 3)
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise ValueError("candidate_count must be a positive integer")
    value = data.get("resource_file")
    if not isinstance(value, str) or not value:
        raise ValueError("resource_file is required")
    resource = (path.parent / Path(value).expanduser()).resolve()
    if not resource.is_file():
        raise FileNotFoundError(resource)
    return {"candidate_count": count, "resource_file": str(resource)}


def resource_files(config):
    return [Path(config["resource_file"])]


def prepare(formula, template, workdir, config, num_structures=None):
    from pymatgen.core import Composition, Lattice, Structure

    from cryoxplorer.generation.export import export_candidates
    from cryoxplorer.generation.registry import hash_resource_files

    assert template is None and "topn" not in config
    with Path(os.environ["P1_FAKE_CALLS"]).open("a") as stream:
        stream.write(json.dumps({"formula": formula, "config": config}) + "\n")
    composition = Composition(formula)
    species = [symbol for symbol, count in composition.as_dict().items() for _ in range(int(count))]
    coords = [[index / len(species), 0, 0] for index in range(len(species))]
    total = config["candidate_count"]
    count = total if num_structures is None else min(total, num_structures)
    candidates = [{"structure": Structure(Lattice.cubic(4 + index / 100), species, coords)} for index in range(count)]
    cells = export_candidates(candidates, workdir / "candidates")
    return {
        "kind": "candidates",
        "cells": cells,
        "generated_count": total,
        "resource_sha256": hash_resource_files(resource_files(config)),
    }
