"""Test-only multi-condition sampler; no model, external service, or production registration."""

import os
from pathlib import Path


def normalize_config(data, path, runtime_options):
    if runtime_options or set(data) - {"compositions", "resource_file", "fail"}:
        raise ValueError("Unsupported fake settings")
    config = dict(data)
    if "compositions" in data and (
        not isinstance(data["compositions"], list) or any(not isinstance(v, str) for v in data["compositions"])
    ):
        raise ValueError("compositions must be a list of strings")
    if "resource_file" in data:
        resource = (path.parent / data["resource_file"]).resolve()
        if not resource.is_file():
            raise FileNotFoundError(resource)
        config["resource_file"] = str(resource)
    return config


def resource_files(config):
    return [Path(config["resource_file"])] if "resource_file" in config else []


def normalize_conditions(mode, conditions, config):
    from pymatgen.core import Composition, Element

    if mode == "formula" and set(conditions) == {"formula"}:
        if not Composition(conditions["formula"]):
            raise ValueError("Empty composition")
        return dict(conditions)
    if mode == "chemical_system" and set(conditions) == {"chemical_system"}:
        value = conditions["chemical_system"]
        values = value.split("-") if isinstance(value, str) else value
        if not isinstance(values, list) or not values or len(set(values)) != len(values):
            raise ValueError("Invalid chemical_system")
        return {"chemical_system": sorted(Element(v).symbol for v in values)}
    if mode == "unconditional" and not conditions:
        return {}
    if mode == "property" and set(conditions) == {"max_atoms"}:
        n = conditions["max_atoms"]
        if isinstance(n, int) and not isinstance(n, bool) and n > 0:
            return {"max_atoms": n}
    raise ValueError("Unsupported or conflicting conditions")


def validate_candidate(mode, conditions, info):
    if mode == "chemical_system" and set(info["composition"]) != set(conditions["chemical_system"]):
        raise ValueError("Candidate elements disagree with chemical_system")
    if mode == "property" and info["atom_count"] > conditions["max_atoms"]:
        raise ValueError("Candidate violates max_atoms")


def prepare_task(request, template, workdir, config, num_structures=None):
    from pymatgen.core import Composition, Lattice, Structure

    from cryoxplorer.generation.export import export_candidates
    from cryoxplorer.generation.registry import hash_resource_files

    with Path(os.environ["P2_FAKE_CALLS"]).open("a") as stream:
        stream.write(request["task_id"] + "\n")
    if config.get("fail"):
        raise ValueError("Injected generator failure")
    default = [request["conditions"]["formula"]] if request["generation_mode"] == "formula" else ["Li2O", "LiO"]
    formulas = config.get("compositions", default)
    cells = []
    (workdir / "candidates").mkdir()
    for i, formula in enumerate(formulas[:num_structures] if num_structures is not None else formulas):
        target = workdir / "candidates" / f"candidate-{i + 1:03d}.cell"
        if formula == "broken":
            target.write_text("malformed CELL")
        else:
            comp = Composition(formula)
            from math import gcd

            factor = gcd(*(int(n) for n in comp.as_dict().values()))
            base = comp / factor
            species = [e for e, n in base.as_dict().items() for _ in range(int(n))]
            structure = Structure(Lattice.cubic(5), species, [[j / len(species), 0, 0] for j in range(len(species))])
            structure.make_supercell([int(factor), 1, 1])
            (exported,) = export_candidates([{"structure": structure}], workdir / f"export-{i}")
            exported.rename(target)
        cells.append(target)
    return {
        "kind": "candidates",
        "cells": cells,
        "generated_count": len(formulas),
        "resource_sha256": hash_resource_files(resource_files(config)),
        "composition": {"Fake": 99},
    }
