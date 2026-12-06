from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import symmetrix.extract_mace_data as symmetrix_extract
from ase.io import read
from mace.calculators import MACECalculator
from symmetrix import Symmetrix


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate MACE checkpoint parity between ASE and Symmetrix.")
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--cell", type=Path, required=True)
    parser.add_argument("--json", type=Path, required=True, dest="json_path")
    parser.add_argument("--atomic-number", type=int, action="append", required=True, dest="atomic_numbers")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    model_path = args.model.resolve()
    cell_path = args.cell.resolve()
    json_path = args.json_path.resolve()
    mace = MACECalculator(model_paths=str(model_path), device="cpu", default_dtype="float64")
    data = symmetrix_extract.extract_mace_data(model_path, species=sorted(set(args.atomic_numbers)))
    json_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = json_path.with_suffix(json_path.suffix + ".tmp")
    temporary.write_text(json.dumps(data), encoding="utf-8")
    temporary.replace(json_path)

    atoms = read(cell_path, format="castep-cell")
    atoms.calc = mace
    mace_energy = float(atoms.get_potential_energy())
    mace_forces = atoms.get_forces().copy()
    mace_stress = atoms.get_stress().copy()
    atoms.calc = Symmetrix(str(json_path), dtype="float64", use_kokkos=True)
    symmetrix_energy = float(atoms.get_potential_energy())
    symmetrix_forces = atoms.get_forces().copy()
    symmetrix_stress = atoms.get_stress().copy()
    result = {
        "model": str(model_path),
        "cell": str(cell_path),
        "symmetrix_json": str(json_path),
        "energy_difference_ev": abs(mace_energy - symmetrix_energy),
        "energy_difference_ev_per_atom": abs(mace_energy - symmetrix_energy) / len(atoms),
        "max_force_difference_ev_per_angstrom": float(np.max(np.abs(mace_forces - symmetrix_forces))),
        "max_stress_difference_ev_per_angstrom3": float(np.max(np.abs(mace_stress - symmetrix_stress))),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
