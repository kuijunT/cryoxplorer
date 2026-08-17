from pathlib import Path

import pandas as pd
from pymatgen.core import Lattice, Structure
from pymatgen.io.cif import CifWriter

from airss_benchmark.datasets.benchmark import export_benchmark, read_from_csv, select_structures


def test_read_from_csv(tmp_path: Path) -> None:
    structure = Structure(Lattice.cubic(5.43), ["Si", "Si"], [[0, 0, 0], [0.25, 0.25, 0.25]])
    input_path = tmp_path / "input.csv"
    pd.DataFrame(
        [{"material_id": "test-1", "formula": "Si", "cif_string": str(CifWriter(structure)), "source": "test"}]
    ).to_csv(input_path, index=False)

    result = read_from_csv(input_path)

    assert len(result) == 1
    assert result.loc[0, "material_id"] == "test-1"
    assert result.loc[0, "structure"].composition.reduced_formula == "Si"


def test_select_and_export_benchmark(tmp_path: Path) -> None:
    structure = Structure(Lattice.cubic(5.43), ["Si"], [[0, 0, 0]])
    analyzed = pd.DataFrame(
        [
            {
                "source": "test",
                "material_id": f"test-{index}",
                "formula": "Si",
                "structure": structure,
                "complexity_score": float(index),
                "n_atoms": 1,
                "n_elements": 1,
                "n_inequivalent_sites": 1,
                "crystal_system": "cubic",
            }
            for index in range(1, 9)
        ]
    )

    selected = select_structures(analyzed, selected_levels=("L1", "L8"), n_per_level=1, random_seed=1)
    csv_root = export_benchmark(selected, dataset="test", output_dir=tmp_path)
    exported = pd.concat([pd.read_csv(csv_root / "L1.csv"), pd.read_csv(csv_root / "L8.csv")])

    assert csv_root == tmp_path / "test" / "csv"
    assert not (tmp_path / "test" / "systems.csv").exists()
    assert set(exported["difficulty"]) == {"L1", "L8"}
    assert all(Path(path).is_file() for path in exported["reference_cif"])
    assert all(Path(path).parent.name in {"L1", "L8"} for path in exported["reference_cif"])
    assert (tmp_path / "test" / "csv" / "L1.csv").is_file()
