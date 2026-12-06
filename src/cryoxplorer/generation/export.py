"""Export ordered structures as ordinary replay CELL inputs, with optional JSON sidecars."""

import json
from pathlib import Path
from time import strftime
from uuid import uuid4

import numpy as np
from pymatgen.core import Structure

from cryoxplorer.paths import contains_symlink


def export_candidates(candidates: list[dict], output_dir: Path, *, save_metadata: bool = False) -> list[Path]:
    """Write formula-timestamp-order-uuid6.cell to a new directory, preserving candidate order.

    Each candidate supplies a pymatgen Structure and optional metadata. For Workflow replay, use
    ``<input_root>/<normalized_formula>/generation`` as output_dir. JSON sidecars are human-readable
    attachments only; Workflow neither reads nor requires them. Existing directories are refused.
    """
    from ase.atoms import Atoms
    from ase.calculators.castep import Castep
    from ase.io import read, write
    from pymatgen.io.ase import AseAtomsAdaptor

    from cryoxplorer.datasets.schema import normalize_formula

    if not isinstance(save_metadata, bool):
        raise TypeError("save_metadata must be a boolean")
    if not candidates:
        raise ValueError("No TCSP candidates to export")
    output_dir = Path(output_dir).expanduser().absolute()
    if contains_symlink(output_dir):
        raise ValueError("Export directory cannot contain a symlink")
    width = max(4, len(str(len(candidates))))
    timestamp = strftime("%y%m%d-%H%M%S")
    names, sidecars = [], []
    # Validate before creating the output directory; metadata is not consulted in CELL-only mode.
    for order, candidate in enumerate(candidates, 1):
        structure = candidate["structure"]
        if (
            not isinstance(structure, Structure)
            or not len(structure)
            or not structure.is_ordered
            or not np.isfinite(structure.lattice.matrix).all()
            or not np.isfinite(structure.frac_coords).all()
            or not np.isfinite(structure.volume)
            or structure.volume <= 0
        ):
            raise ValueError(f"Invalid export structure at candidate {order}")
        formula = normalize_formula(structure.composition.formula)
        names.append(f"{formula}-{timestamp}-{order:0{width}d}-{uuid4().hex[:6]}.cell")
        if save_metadata:
            sidecars.append(
                json.dumps(
                    {"export_order": order, "cell_file": names[-1], "metadata": candidate.get("metadata", {})},
                    ensure_ascii=False,
                    indent=2,
                    allow_nan=False,
                )
                + "\n"
            )
    output_dir.mkdir(parents=True, exist_ok=False)
    created, cells = [], []
    try:
        for order, candidate in enumerate(candidates, 1):
            structure = candidate["structure"]
            path = output_dir / names[order - 1]
            atoms = AseAtomsAdaptor.get_atoms(structure)
            # Provide an offline cell description so ASE's writer never probes a CASTEP executable.
            assert isinstance(atoms, Atoms), "get_atoms returned unexpected type"
            atoms.calc = Castep(keyword_tolerance=3, check_castep_version=False)
            with path.open("x") as stream:
                created.append(path)
                write(stream, atoms, format="castep-cell", positions_frac=True, precision=16)
            _restored = read(path, format="castep-cell", calculator_args={"keyword_tolerance": 3})
            assert not isinstance(_restored, list), "CELL read returned multiple frames"
            restored = AseAtomsAdaptor.get_structure(_restored)  # type: ignore[arg-type]
            if (
                len(restored) != len(structure)
                or restored.species != structure.species
                or restored.composition != structure.composition
                or not np.allclose(restored.lattice.matrix, structure.lattice.matrix, rtol=0, atol=1e-8)
            ):
                raise ValueError(f"CELL roundtrip changed lattice or species: {path.name}")
            delta = restored.frac_coords - structure.frac_coords
            if not np.allclose(delta - np.rint(delta), 0, rtol=0, atol=1e-8):
                raise ValueError(f"CELL roundtrip changed fractional coordinates: {path.name}")
            cells.append(path)
            if save_metadata:
                metadata_path = path.with_suffix(".json")
                with metadata_path.open("x") as stream:
                    created.append(metadata_path)
                    stream.write(sidecars[order - 1])
    except BaseException:
        # Remove only files created by this call; never delete a pre-existing candidate directory.
        for path in reversed(created):
            path.unlink(missing_ok=True)
        try:
            output_dir.rmdir()
        except OSError:
            pass
        raise
    return cells
