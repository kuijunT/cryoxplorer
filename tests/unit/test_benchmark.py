from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from pymatgen.core import Lattice, Structure
from pymatgen.io.cif import CifWriter

import cryoxplorer.datasets.benchmark as benchmark_module
from cryoxplorer.datasets.benchmark import (
    build_balanced_levels,
    export_benchmark,
    read_from_csv,
    select_structures,
    split_structures_by_difficulty,
)


class FakeSummary:
    def __init__(self, documents):
        self.documents = documents

    def search(self, **kwargs):
        if "material_ids" in kwargs:
            requested = set(kwargs["material_ids"])
            return [item for item in self.documents if item.material_id in requested]
        requested = set(kwargs["formula"])
        return [item for item in self.documents if item.structure.composition.reduced_formula in requested]


class FakeMPRester:
    summary = None

    def __init__(self, api_key, timeout):
        self.materials = SimpleNamespace(summary=self.summary)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None


def test_read_metadata_csv_fetches_mp_structure(monkeypatch, tmp_path: Path) -> None:
    structure = Structure(Lattice.cubic(5.43), ["Si"], [[0, 0, 0]])
    FakeMPRester.summary = FakeSummary(
        [SimpleNamespace(material_id="mp-1", structure=structure, energy_above_hull=0.0)]
    )
    monkeypatch.setattr("mp_api.client.MPRester", FakeMPRester)
    input_path = tmp_path / "metadata.csv"
    input_path.write_text("material_id,pretty_formula\nmp-1,Si\n", encoding="utf-8")

    result = read_from_csv(input_path, api_key="secret")

    assert result.loc[0, "source"] == "Materials Project"
    assert result.loc[0, "formula"] == "Si"
    assert result.loc[0, "structure"].composition.reduced_formula == "Si"


def test_read_metadata_csv_keeps_one_lowest_hull_structure_per_formula(monkeypatch, tmp_path: Path) -> None:
    structure = Structure(Lattice.cubic(5.43), ["Si"], [[0, 0, 0]])
    FakeMPRester.summary = FakeSummary(
        [
            SimpleNamespace(material_id="mp-2", structure=structure, energy_above_hull=0.0),
            SimpleNamespace(material_id="mp-1", structure=structure, energy_above_hull=0.2),
        ]
    )
    monkeypatch.setattr("mp_api.client.MPRester", FakeMPRester)
    input_path = tmp_path / "metadata.csv"
    input_path.write_text("material_id,formula\nmp-2,Si\nmp-1,Si\n", encoding="utf-8")

    result = read_from_csv(input_path, api_key="secret")

    assert len(result) == 1
    assert result.loc[0, "material_id"] == "mp-2"


def test_read_metadata_csv_prefers_material_id_when_formula_present(monkeypatch, tmp_path: Path) -> None:
    structure = Structure(Lattice.cubic(5.43), ["Si"], [[0, 0, 0]])
    FakeMPRester.summary = FakeSummary(
        [
            SimpleNamespace(material_id="mp-1", structure=structure, energy_above_hull=0.2),
            SimpleNamespace(material_id="mp-2", structure=structure, energy_above_hull=0.0),
        ]
    )
    monkeypatch.setattr("mp_api.client.MPRester", FakeMPRester)
    input_path = tmp_path / "metadata.csv"
    input_path.write_text("material_id,formula\nmp-1,Si\n", encoding="utf-8")

    result = read_from_csv(input_path, api_key="secret")

    assert result.loc[0, "material_id"] == "mp-1"


def test_read_metadata_csv_uses_material_id_without_formula(monkeypatch, tmp_path: Path) -> None:
    structure = Structure(Lattice.cubic(5.43), ["Si"], [[0, 0, 0]])
    FakeMPRester.summary = FakeSummary(
        [SimpleNamespace(material_id="mp-1", structure=structure, energy_above_hull=0.0)]
    )
    monkeypatch.setattr("mp_api.client.MPRester", FakeMPRester)
    input_path = tmp_path / "metadata.csv"
    input_path.write_text("material_id\nmp-1\n", encoding="utf-8")

    result = read_from_csv(input_path, api_key="secret")

    assert result.loc[0, "material_id"] == "mp-1"
    assert result.loc[0, "formula"] == "Si"


def test_read_metadata_csv_reports_missing_reference(monkeypatch, tmp_path: Path, capsys) -> None:
    FakeMPRester.summary = FakeSummary([])
    monkeypatch.setattr("mp_api.client.MPRester", FakeMPRester)
    input_path = tmp_path / "metadata.csv"
    input_path.write_text("material_id,formula\nmp-missing,DyCu\n", encoding="utf-8")

    with pytest.raises(ValueError, match="没有找到有效参考结构"):
        read_from_csv(input_path, api_key="secret")

    output = capsys.readouterr().out
    assert "formula=DyCu" in output
    assert "material_id=mp-missing" in output


def test_read_from_csv_rejects_inline_cif_input(tmp_path: Path) -> None:
    input_path = tmp_path / "inline.csv"
    input_path.write_text("formula,cif_string\nSi,not-a-cif\n", encoding="utf-8")

    with pytest.raises(ValueError, match="不再支持 cif_string"):
        read_from_csv(input_path)


def test_read_metadata_csv_treats_pandas_missing_values_as_empty(tmp_path: Path) -> None:
    structure = Structure(Lattice.cubic(5.43), ["Si"], [[0, 0, 0]])
    reference_path = tmp_path / "reference.cif"
    reference_path.write_text(str(CifWriter(structure)), encoding="utf-8")
    input_path = tmp_path / "metadata.csv"
    input_path.write_text(
        "formula,pretty_formula,source,material_id,reference_cif\n,Si,,,reference.cif\n", encoding="utf-8"
    )

    result = read_from_csv(input_path)

    assert result.loc[0, "formula"] == "Si"
    assert result.loc[0, "source"] == "Materials Project"
    assert result.loc[0, "material_id"] == ""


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
    assert set(exported.columns) == {
        "source",
        "material_id",
        "formula",
        "reference_cif",
        "difficulty",
        "complexity_score",
        "n_atoms",
        "n_elements",
        "n_inequivalent_sites",
        "crystal_system",
    }
    assert all(Path(path).is_file() for path in exported["reference_cif"])
    assert all(Path(path).name == "ref_Si.cif" for path in exported["reference_cif"])
    assert all(Path(path).parent.name in {"L1", "L8"} for path in exported["reference_cif"])
    assert exported["complexity_score"].is_monotonic_increasing
    assert (tmp_path / "test" / "csv" / "L1.csv").is_file()


def test_split_structures_by_difficulty_balances_four_levels() -> None:
    analyzed = pd.DataFrame(
        {
            "material_id": [f"mp-{index}" for index in range(8)],
            "complexity_score": [float(index) for index in range(8)],
        }
    )

    result = split_structures_by_difficulty(analyzed)

    assert result["difficulty"].tolist() == ["L1", "L1", "L3", "L3", "L5", "L5", "L8", "L8"]


def test_build_balanced_levels_exports_four_files(monkeypatch, tmp_path: Path) -> None:
    structure = Structure(Lattice.cubic(5.43), ["Si"], [[0, 0, 0]])
    analyzed = pd.DataFrame(
        [
            {
                "source": "test",
                "material_id": f"test-{index}",
                "formula": f"Si{index + 1}",
                "structure": structure,
                "complexity_score": float(index),
                "n_atoms": 1,
                "n_elements": 1,
                "n_inequivalent_sites": 1,
                "crystal_system": "cubic",
            }
            for index in range(8)
        ]
    )
    monkeypatch.setattr(benchmark_module, "analyze_structures", lambda *args, **kwargs: analyzed)

    build_balanced_levels(analyzed, dataset="balanced", output_dir=tmp_path)

    csv_root = tmp_path / "balanced" / "csv"
    assert {path.name for path in csv_root.glob("*.csv")} == {"L1.csv", "L3.csv", "L5.csv", "L8.csv"}
    assert all(len(pd.read_csv(csv_root / level)) == 2 for level in ("L1.csv", "L3.csv", "L5.csv", "L8.csv"))
