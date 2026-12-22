"""Typed three-dimensional atomic PyXtal constraints, in Å, degrees and fractional coordinates."""

import re
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from itertools import combinations_with_replacement
from typing import cast

import numpy as np


def _finite(value):
    return type(value) in (int, float) and abs(value) <= sys.float_info.max


def validate_control(key, value):
    """Validate nested input before looking up optional PyXtal symmetry data."""
    from pymatgen.core import Element

    def element(symbol):
        return isinstance(symbol, str) and Element.is_valid_symbol(symbol)

    if key == "lattice":
        if not isinstance(value, dict) or set(value) != {"a", "b", "c", "alpha", "beta", "gamma"}:
            raise ValueError("lattice requires a, b, c (Å) and alpha, beta, gamma (degrees)")
        if not all(_finite(v) and v > 0 for v in value.values()) or any(
            value[k] >= 180 for k in ("alpha", "beta", "gamma")
        ):
            raise ValueError("lattice lengths must be positive and angles strictly between 0 and 180°")
    elif key == "sites":
        if not isinstance(value, dict) or not value:
            raise ValueError("sites requires an element mapping")
        for symbol, rows in value.items():
            if not element(symbol) or not isinstance(rows, list) or not rows:
                raise ValueError(f"Invalid sites for {symbol}, expected a nonempty list")
            for row in rows:
                if not isinstance(row, dict) or set(row) - {"wyckoff", "coords"}:
                    raise ValueError("sites entries require wyckoff and optional coords")
                label = row.get("wyckoff")
                if not isinstance(label, str) or not re.fullmatch(r"[1-9][0-9]*[a-zA-Z]", label):
                    raise ValueError(f"Invalid sites wyckoff label for {symbol}")
                if "coords" in row:
                    coords = row["coords"]
                    if not isinstance(coords, list) or len(coords) != 3 or not all(_finite(x) for x in coords):
                        raise ValueError("sites coords must contain three finite fractional coordinates")
    elif key == "element_pairs":
        if not isinstance(value, list) or not value:
            raise ValueError("element_pairs must contain at least one distance")
        seen = set()
        for row in value:
            if not isinstance(row, dict) or set(row) != {"elements", "distance"}:
                raise ValueError("element_pairs entries require elements and distance")
            pair = row["elements"]
            if not isinstance(pair, list) or len(pair) != 2 or not all(element(s) for s in pair):
                raise ValueError("element_pairs requires two valid element symbols per pair")
            if not _finite(row["distance"]) or row["distance"] <= 0:
                raise ValueError("element_pairs distance must be positive in Å")
            symbols = tuple(sorted(pair))
            if symbols in seen:
                raise ValueError(f"Duplicate element_pairs entry for {symbols}")
            seen.add(symbols)


@dataclass(frozen=True)
class HallBasis:
    """Map PyXtal's standard cell into the requested setting using its Hall table.

    For row lattice vectors A and fractional rows x the convention is
    A_selected = P @ A_standard and x_standard = x_selected @ P + origin.
    The hexagonal to rhombohedral reduction has index three.
    """

    matrix: np.ndarray
    origin: np.ndarray
    index: int

    def label(self, wp):
        """Return the site multiplicity in the selected cell with the native Wyckoff letter."""
        return f"{wp.multiplicity // self.index}{wp.letter}"

    def representative(self, wp):
        """Express a representative in the selected basis, keeping native free parameters."""
        from pymatgen.core.operations import SymmOp

        if wp.index == 0:
            return "x, y, z"
        op = wp.ops[0]
        rotation = np.linalg.solve(self.matrix.T, op.rotation_matrix)
        offset = np.linalg.solve(self.matrix.T, op.translation_vector - self.origin)
        return SymmOp.from_rotation_and_translation(rotation, np.round(offset, 12) % 1).as_xyz_str()

    def transform(self, structure):
        """Change basis and remove only redundant centering images on H to R conversion."""
        from pymatgen.core import Structure

        if np.array_equal(self.matrix, np.eye(3)) and not self.origin.any():
            return structure
        result = Structure(
            self.matrix @ structure.lattice.matrix,
            structure.species,
            (structure.frac_coords - self.origin) @ np.linalg.inv(self.matrix),
            to_unit_cell=True,
        )
        if self.index == 3:
            result.merge_sites(tol=1e-6, mode="delete")
            if len(result) * 3 != len(structure):
                raise ValueError("Unexpected number of rhombohedral lattice images")
        return result


def _group(number, hall):
    """Sample in PyXtal's reference setting to preserve its asymmetric unit and site tables."""
    from pyxtal.symmetry import Group, Hall

    choices = Hall(number, permutation=True)
    selected = hall if hall is not None else choices.hall_default
    if selected not in choices.hall_numbers:
        raise ValueError(f"hall_number {hall} does not belong to space_group {number}")
    # Use P for both directions. In 1.1.5 the explicit inverse origin for some
    # permuted settings disagrees with P, and :R retains the :H multiplicities.
    matrix, origin = choices.Ps[list(choices.hall_numbers).index(selected)]
    index = round(1 / abs(np.linalg.det(matrix)))
    return Group(number), HallBasis(matrix, origin % 1, index), choices


def symmetry_options(number, hall=None):
    """Return the installed setting's Wyckoff labels without loading a model or sampling."""
    from cryoxplorer.generation.parameters import CRYSTAL, validate_parameters

    values = {"space_group": number}
    if hall is not None:
        values["hall_number"] = hall
    validate_parameters(values, CRYSTAL)
    group, basis, choices = _group(number, hall)
    return {
        "space_group": number,
        "default_hall": int(choices.hall_default),
        "hall_number": int(hall or choices.hall_default),
        "halls": [
            {"number": int(n), "symbol": str(symbol)}
            for n, symbol in zip(choices.hall_numbers, choices.hall_symbols, strict=True)
        ],
        "cell_multiplier": int(group.cellsize()) // basis.index,
        "sites": [
            {
                "label": basis.label(wp),
                "multiplicity": len(wp) // basis.index,
                "representative": basis.representative(wp),
            }
            for wp in group
        ],
    }


def _fixed_lattice(values, group, basis, rng):
    """Require the metric tensor to be invariant under every rotation of this Hall setting."""
    from pymatgen.core import Lattice
    from pyxtal.lattice import Lattice as PyXtalLattice

    angles = [values[k] for k in ("alpha", "beta", "gamma")]
    if sum(angles) >= 360 or 2 * max(angles) >= sum(angles):
        raise ValueError("lattice angles give a singular or impossible cell")
    cell = Lattice.from_parameters(**values)
    if not np.isfinite(cell.volume) or cell.volume <= 1e-10:
        raise ValueError("lattice must have a finite positive volume")
    matrix = np.linalg.solve(basis.matrix, cell.matrix)
    rotations = np.array([op.rotation_matrix for op in group[0].ops])
    metric = matrix @ matrix.T
    if not np.allclose(rotations.transpose(0, 2, 1) @ metric @ rotations, metric, rtol=1e-7, atol=1e-7):
        raise ValueError(f"lattice is incompatible with the selected Hall setting of space group {group.number}")
    return PyXtalLattice.from_matrix(matrix, ltype=group.lattice_type, reset=False, random_state=rng)


def _sites(requested, counts, group, basis):
    """Resolve labels by species and reserve non-repeatable orbits before filling free sites."""
    from pyxtal.util import get_wyc_from_comp

    if set(requested) - counts.keys():
        raise ValueError("sites contains an element absent from this formula")
    positions = {basis.label(wp): wp for wp in group}
    occupied = set()
    fixed_points = set()
    remaining = counts.copy()
    sites = []
    for symbol in counts:
        rows = []
        for row in requested.get(symbol, []):
            label = row["wyckoff"]
            wp = positions.get(label)
            if wp is None or label in occupied:
                raise ValueError(f"Invalid or already occupied Wyckoff site {label} for {group.symbol}")
            if wp.get_dof() == 0:
                occupied.add(label)
            remaining[symbol] -= wp.multiplicity
            if "coords" in row:
                point = np.asarray(row["coords"], dtype=float) % 1 @ basis.matrix + basis.origin
                # A wrapped R coordinate can lift to three centering images in H.
                for k in range(basis.index):
                    xyz = (point + k * basis.matrix[0]) % 1
                    delta = wp.ops[0].operate(xyz) - xyz
                    if np.allclose(delta, np.rint(delta), atol=1e-8, rtol=0):
                        break
                else:
                    raise ValueError(f"sites coords are not a representative of {label} ({basis.representative(wp)})")
                orbit = {tuple(np.round(op.operate(xyz), 8) % 1) for op in wp.ops}
                if len(orbit) != wp.multiplicity:
                    raise ValueError(f"sites coords reduce the multiplicity of {label}")
                if fixed_points & orbit:
                    raise ValueError(f"sites coords overlap a previously specified orbit at {label}")
                fixed_points.update(orbit)
                rows.append((wp.get_label(), *xyz))
            else:
                rows.append(wp.get_label())
        sites.append(rows or None)

    if any(v < 0 for v in remaining.values()):
        raise ValueError("Requested Wyckoff multiplicities exceed the cell counts")
    residual = [n for n in remaining.values() if n]
    if residual:
        free = {wp.multiplicity for wp in group if wp.get_dof() > 0}
        fixed = Counter(wp.multiplicity for key, wp in positions.items() if key not in occupied and not wp.get_dof())
        base = sorted(free | fixed.keys(), reverse=True)
        bounds = [None if n in free else fixed[n] for n in base]
        # PyXtal 1.1.5 consumes a list of counts and None for unbounded multiplicities,
        # despite its scalar annotation. This mirrors Group.check_compatible.
        solve = cast(Callable[..., list], get_wyc_from_comp)
        if not solve(residual, base, bounds, max_wyc=1):
            raise ValueError("Remaining atom counts cannot occupy the available Wyckoff sites")
    return sites


def crystal_options(config, counts, rng=None):
    """Return conventional output counts and the optional arguments to atomic from_random."""
    options = {
        "group": config["space_group"],
        "numIons": list(counts.values()),
        "conventional": config.get("conventional", True),
    }
    if (
        not any(config.get(k) for k in ("hall_number", "lattice", "sites", "element_pairs", "use_asu"))
        and options["conventional"]
    ):
        return counts, options, None
    from pyxtal.tolerance import Tol_matrix

    hall = config.get("hall_number")
    group, basis, choices = _group(config["space_group"], hall)
    if hall is not None:
        options.update(group=int(choices.hall_default), use_hall=True)
    options["use_asu"] = config.get("use_asu", False)
    # Conventional counts refer to the selected cell. Native primitive input
    # is multiplied by group.cellsize() automatically in the standard basis.
    if options["conventional"]:
        options["numIons"] = [n * basis.index for n in counts.values()]
    multiplier = basis.index if options["conventional"] else int(group.cellsize())
    native = {s: n * multiplier for s, n in counts.items()}
    expected = {s: n // basis.index for s, n in native.items()}
    if config.get("lattice"):
        options["lattice"] = _fixed_lattice(config["lattice"], group, basis, rng)
    if config.get("sites"):
        options["sites"] = _sites(config["sites"], native, group, basis)
    if config.get("element_pairs") or config.get("sites") or config.get("lattice"):
        tm = Tol_matrix(prototype="atomic", factor=config["t_factor"])
        for row in config.get("element_pairs", []):
            if set(row["elements"]) - counts.keys():
                raise ValueError("element_pairs contains an element absent from this formula")
            first, second = row["elements"]
            tm.set_tol(first, second, row["distance"])
            if tm.get_tol(first, second) != row["distance"]:
                raise ValueError(f"PyXtal cannot assign a distance to {first}-{second}")
        options["tm"] = tm
    return expected, options, basis


def verify_constraints(crystal, structure, config, basis=None, tm=None):
    """Recheck requested orbits, fixed cell metric and periodic pair distances after construction."""
    if config.get("sites"):
        actual = Counter(
            (site.specie, basis.label(site.wp) if basis else site.wp.get_label()) for site in crystal.atom_sites
        )
        required = Counter((s, row["wyckoff"]) for s, rows in config["sites"].items() for row in rows)
        if required - actual:
            raise ValueError("Generated Wyckoff sites differ from the requested sites")
        for symbol, rows in config["sites"].items():
            for row in rows:
                if "coords" not in row:
                    continue
                indices = list(structure.indices_from_symbol(symbol))
                delta = structure.frac_coords[indices] - row["coords"]
                if not np.any(np.all(np.abs(delta - np.rint(delta)) < 1e-7, axis=1)):
                    raise ValueError(f"Generated {symbol} site does not contain the requested fractional coordinates")
    if config.get("lattice"):
        for key, value in config["lattice"].items():
            if not np.isclose(getattr(structure.lattice, key), value, atol=1e-7, rtol=1e-7):
                raise ValueError(f"Generated lattice differs from fixed {key}")
    if tm is None:
        return
    from ase.geometry import minkowski_reduce

    # The shortest periodic self-image is needed even when a species occurs just once.
    reduced, _ = minkowski_reduce(structure.lattice.matrix)
    image = np.linalg.norm(reduced, axis=1).min()
    symbols = sorted(structure.composition.get_el_amt_dict())
    for a, b in combinations_with_replacement(symbols, 2):
        minimum = tm.get_tol(a, b)
        if minimum is None:
            continue
        i, j = structure.indices_from_symbol(a), structure.indices_from_symbol(b)
        distances = structure.lattice.get_all_distances(structure.frac_coords[list(i)], structure.frac_coords[list(j)])
        if a == b:
            np.fill_diagonal(distances, image)
        if distances.min() + 1e-8 < minimum:
            raise ValueError(f"Generated {a}-{b} distance is below the requested minimum in Å")
