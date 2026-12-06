"""Offline CELL handoff and deployment checks; no Workflow or process management."""

import hashlib
import json
from importlib.metadata import version
from pathlib import Path
from time import strftime
from uuid import uuid4


def verify(config, module_file, project):
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA generation requested but CUDA is unavailable")
    for name, expected in json.loads(Path(config["environment_file"]).read_text())["versions"].items():
        if expected is not None and version(name) != expected:
            raise ValueError(f"External dependency changed: {name}")
    for name, declared in config["external_files"].items():
        actual = Path(module_file).with_name(name)
        if hashlib.sha256(actual.read_bytes()).digest() != hashlib.sha256(Path(declared).read_bytes()).digest():
            raise ValueError(f"External Adapter source differs: {name}")
    module = __import__("mattergen" if project == "mattergen" else "diffcsp")
    if not Path(module.__file__).resolve().is_relative_to(Path(config["source_root"]).resolve()):
        raise ValueError("Imported upstream differs from declared source_root")


def export(structures, workdir, generated, errors):
    import numpy as np
    from ase.calculators.castep import Castep
    from ase.io import read, write
    from pymatgen.io.ase import AseAtomsAdaptor

    directory = workdir / "candidates"
    directory.mkdir(exist_ok=False)
    cells = []
    for index, structure in enumerate(structures, 1):
        path = None
        try:
            if (
                not len(structure)
                or not structure.is_ordered
                or not np.isfinite(structure.volume)
                or structure.volume <= 0
                or not np.isfinite(structure.lattice.matrix).all()
                or not np.isfinite(structure.frac_coords).all()
            ):
                raise ValueError("Invalid periodic endpoint")
            formula = structure.composition.reduced_formula
            if any(x not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789()." for x in formula):
                raise ValueError("Unsafe composition name")
            path = directory / f"{formula}-{strftime('%y%m%d-%H%M%S')}-{index:04d}-{uuid4().hex[:6]}.cell"
            atoms = AseAtomsAdaptor.get_atoms(structure)
            atoms.calc = Castep(keyword_tolerance=3, check_castep_version=False)
            with path.open("x") as stream:
                write(stream, atoms, format="castep-cell", positions_frac=True, precision=16)
            restored = read(path, format="castep-cell", calculator_args={"keyword_tolerance": 3})
            delta = restored.get_scaled_positions(wrap=False) - structure.frac_coords
            if (
                list(restored.get_chemical_symbols()) != [str(x) for x in structure.species]
                or not np.allclose(restored.cell.array, structure.lattice.matrix, rtol=0, atol=1e-8)
                or not np.allclose(delta - np.round(delta), 0, rtol=0, atol=1e-8)
            ):
                raise ValueError("CELL roundtrip changed structure")
            cells.append(path)
        except (ValueError, TypeError, AttributeError) as error:
            if path is not None:
                path.unlink(missing_ok=True)
            errors.append({"sample_index": index, "error": str(error)})
    if not cells:
        raise ValueError(f"No exportable model endpoints: {errors}")
    return {"kind": "candidates", "cells": cells, "generated_count": generated, "candidate_errors": errors}
