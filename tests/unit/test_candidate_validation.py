import numpy as np
import pytest
from ase import Atoms

from cryoxplorer.candidates import candidate_info, inspect_input


@pytest.mark.parametrize(
    "kind", ["empty", "nan_positions", "inf_lattice", "singular", "nonperiodic", "unknown_element"]
)
def test_invalid_periodic_structure_is_rejected(tmp_path, monkeypatch, kind):
    from ase import io

    atoms = Atoms("LiO", positions=[[0, 0, 0], [1, 1, 1]], cell=[4, 4, 4], pbc=True)
    if kind == "empty":
        atoms = Atoms(cell=[4, 4, 4], pbc=True)
    if kind == "nan_positions":
        atoms.positions[0, 0] = np.nan
    if kind == "inf_lattice":
        atoms.cell[0, 0] = np.inf
    if kind == "singular":
        atoms.cell[1] = atoms.cell[0]
    if kind == "nonperiodic":
        atoms.pbc = [True, True, False]
    if kind == "unknown_element":
        atoms.numbers[0] = 0
    path = tmp_path / "candidate.cell"
    path.write_text("fake parser input")
    monkeypatch.setattr(io, "read", lambda *args, **kwargs: atoms)
    with pytest.raises(ValueError, match="Candidate requires"):
        candidate_info(path)


def test_invalid_empty_cell_error_is_stable_across_staging_paths(tmp_path):
    errors = []
    for name in ["preparing", "prepared", "public"]:
        path = tmp_path / name / "x.cell"
        path.parent.mkdir()
        path.write_bytes(b"")
        info, error = inspect_input(path, {"formulas": ["Si"]}, "Si")
        assert not info and error
        errors.append(error)
    assert len(set(errors)) == 1
