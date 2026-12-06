"""Bounded, fixed-composition PyXtal preparation through the existing Candidates protocol."""

import json
import re
from importlib.metadata import distribution
from pathlib import Path


def normalize_config(data, path, runtime_options):
    if runtime_options:
        raise ValueError(f"Unsupported PyXtal runtime options: {sorted(runtime_options)}")
    unknown = set(data) - {"space_group", "formula_units", "seed", "max_count"}
    if unknown:
        raise ValueError(f"Unsupported PyXtal settings: {sorted(unknown)}")
    result = {"formula_units": 1, "max_count": 10, **data}
    for name, lower, upper in (
        ("space_group", 1, 230),
        ("formula_units", 1, None),
        ("seed", 0, 2**32 - 1),
        ("max_count", 1, None),
    ):
        value = result.get(name)
        if type(value) is not int or value < lower or (upper is not None and value > upper):
            raise ValueError(f"PyXtal {name} must be an integer in [{lower}, {upper or 'unbounded'}]")
    return {**result, "symprec": 0.01, "angle_tolerance": 5.0, "pyxtal_version": distribution("pyxtal").version}


def resource_files(config):
    package = distribution("pyxtal")
    if package.version != config["pyxtal_version"]:
        raise ValueError("Installed PyXtal version changed")
    # Hash implementation and flat symmetry/element tables, excluding example crystals and bytecode.
    files = [
        Path(str(package.locate_file(item))).resolve()
        for item in (package.files or ())
        if (
            item.parts[0] == "pyxtal"
            and (
                item.suffix == ".py"
                or (
                    item.parts[:2] == ("pyxtal", "database")
                    and len(item.parts) == 3
                    and item.suffix in {".csv", ".json"}
                )
            )
        )
        or (item.name in {"METADATA", "RECORD"} and item.parts[0].startswith("pyxtal-"))
    ]
    return sorted({Path(__file__).resolve(), *files})


def _counts(formula, units):
    from pymatgen.core import Composition, Element

    if not isinstance(formula, str) or not formula.strip():
        raise ValueError("PyXtal requires a nonempty formula")
    numbers = re.findall(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)", formula)
    if any(float(number) <= 0 or not float(number).is_integer() for number in numbers):
        raise ValueError("PyXtal formula requires positive integer atom counts")
    composition = Composition(formula)
    if not composition or any(not isinstance(element, Element) for element in composition.elements):
        raise ValueError("PyXtal formula requires valid elements")
    counts = composition.get_el_amt_dict()
    if any(count <= 0 or not float(count).is_integer() for count in counts.values()):
        raise ValueError("PyXtal formula requires positive integer atom counts")
    return {element: int(count) * units for element, count in counts.items()}


def normalize_conditions(mode, conditions, config):
    if mode != "formula" or set(conditions) != {"formula"}:
        raise ValueError("PyXtal supports only a formula condition")
    _counts(conditions["formula"], config["formula_units"])
    return {"formula": conditions["formula"].strip()}


def prepare(formula, template, workdir, config, num_structures=None):
    import numpy as np
    import pyxtal as upstream
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer, SymmetryUndeterminedError
    from pyxtal.msg import Comp_CompatibilityError

    from cryoxplorer.generation.export import export_candidates
    from cryoxplorer.generation.registry import hash_resource_files

    count = 1 if num_structures is None else num_structures
    if type(count) is not int or count < 1:
        raise ValueError("PyXtal num_structures must be a positive integer")
    counts = _counts(formula, config["formula_units"])
    resources = resource_files(config)
    if (
        Path(upstream.__file__).resolve()
        != Path(str(distribution("pyxtal").locate_file("pyxtal/__init__.py"))).resolve()
    ):
        raise ValueError("Imported PyXtal differs from the declared installed package")
    hashes = hash_resource_files(resources)
    rng = np.random.default_rng(config["seed"])
    candidates, errors, generated = [], [], 0
    for index in range(1, count + 1):
        crystal = upstream.pyxtal()
        try:
            crystal.from_random(
                dim=3,
                group=config["space_group"],
                species=list(counts),
                numIons=list(counts.values()),
                conventional=True,
                force_pass=False,
                random_state=rng,
                max_count=config["max_count"],
            )
        except Comp_CompatibilityError as error:
            raise ValueError(
                f"PyXtal incompatible composition {formula} x {config['formula_units']} "
                f"for space group {config['space_group']}: {error}"
            ) from error
        except RuntimeError as error:
            errors.append({"sample_index": index, "reason": "search_exhausted", "error": str(error)})
            continue
        if not crystal.valid:
            errors.append({"sample_index": index, "reason": "search_exhausted", "error": "PyXtal valid=False"})
            continue
        generated += 1
        try:
            structure = crystal.to_pymatgen(resort=False)
            if structure.composition.get_el_amt_dict() != counts:
                raise ValueError(f"Expected {counts}, got {structure.composition.get_el_amt_dict()}")
            if (
                not structure.is_ordered
                or not len(structure)
                or not np.isfinite(structure.volume)
                or structure.volume <= 0
                or not np.isfinite(structure.lattice.matrix).all()
                or not np.isfinite(structure.frac_coords).all()
            ):
                raise ValueError("Invalid periodic structure")
        except (ValueError, RuntimeError, TypeError) as error:
            errors.append({"sample_index": index, "reason": "invalid_structure", "error": str(error)})
            continue
        try:
            actual = SpacegroupAnalyzer(
                structure, symprec=config["symprec"], angle_tolerance=config["angle_tolerance"]
            ).get_space_group_number()
        except (ValueError, RuntimeError, TypeError, SymmetryUndeterminedError) as error:
            errors.append({"sample_index": index, "reason": "symmetry_detection_failed", "error": str(error)})
            continue
        if actual != config["space_group"]:
            errors.append(
                {
                    "sample_index": index,
                    "reason": "space_group_mismatch",
                    "expected": config["space_group"],
                    "actual": actual,
                }
            )
            continue
        candidates.append({"structure": structure})
    if not candidates:
        raise ValueError(f"PyXtal produced no accepted candidates: {json.dumps(errors)}")
    cells = export_candidates(candidates, workdir / "candidates")
    return {
        "kind": "candidates",
        "cells": cells,
        "resource_sha256": hashes,
        "generated_count": generated,
        "candidate_errors": errors,
    }
