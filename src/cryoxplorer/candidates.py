"""Actual periodic CELL identity and composition checks shared by generation and relaxation."""

from collections import Counter
from pathlib import Path


def candidate_info(path: Path):
    import numpy as np
    from ase.io import read
    from pymatgen.core import Composition

    if path.is_symlink() or not path.is_file():
        raise ValueError("Candidate must be a regular CELL file")
    _atoms = read(path, format="castep-cell", calculator_args={"keyword_tolerance": 3})
    assert not isinstance(_atoms, list), "CELL read returned multiple frames"
    atoms = _atoms
    if (
        not len(atoms)
        or not all(atoms.pbc)
        or any(number < 1 for number in atoms.numbers)
        or not np.isfinite(atoms.cell.array).all()
        or not np.isfinite(atoms.positions).all()
        or atoms.cell.rank != 3
        or not np.isfinite(atoms.get_volume())
        or atoms.get_volume() <= 1e-10
    ):
        raise ValueError("Candidate requires atoms, finite nonsingular lattice/coordinates and 3D periodicity")
    composition = dict(sorted(Counter(atoms.get_chemical_symbols()).items()))
    return {
        "composition": composition,
        "atom_count": len(atoms),
        "reduced_formula": Composition(composition).reduced_formula,
    }


def check_conditions(info, spec, key):
    from pymatgen.core import Composition

    from cryoxplorer.identity import fixed_formula

    formula = fixed_formula(spec, key)
    if (
        formula is not None
        and Composition(info["composition"]).reduced_composition != Composition(formula).reduced_composition
    ):
        raise ValueError("Input composition disagrees with formula")
    if "tasks" in spec:
        from cryoxplorer.generation.registry import generator_adapter

        request = spec["tasks"][key]
        adapter = generator_adapter(request["generator"])
        if hasattr(adapter, "validate_candidate"):
            adapter.validate_candidate(request["generation_mode"], request["conditions"], info)
        elif request["generation_mode"] != "formula":
            raise ValueError("Non-formula Adapter must validate actual candidate conditions")


def inspect_input(path, spec, key):
    info = {}
    try:
        info = candidate_info(path)
        check_conditions(info, spec, key)
        return info, ""
    except (OSError, ValueError, TypeError, IndexError, KeyError) as error:
        return info, "Invalid input structure: " + str(error).replace(str(path), "<candidate>")
