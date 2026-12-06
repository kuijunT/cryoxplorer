from __future__ import annotations

import csv
from pathlib import Path
from types import SimpleNamespace

import pytest
from pymatgen.core import Lattice, Structure
from pymatgen.io.cif import CifWriter

from cryoxplorer.datasets import build_dataset, get_mp_references_structure, load_dataset


def write_cif(path: Path, species: str = "Si") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    structure = Structure(Lattice.cubic(4), [species], [[0, 0, 0]])
    path.write_text(str(CifWriter(structure)), encoding="utf-8")


def test_build_dataset_from_formula_csv_and_user_reference(tmp_path: Path) -> None:
    write_cif(tmp_path / "references" / "ref_Si.cif")
    input_csv = tmp_path / "formulas.csv"
    input_csv.write_text("formula\nSi\n", encoding="utf-8")

    dataset_path = build_dataset(input_csv, tmp_path / "dataset", reference_dir=tmp_path / "references")

    rows = load_dataset(dataset_path)
    assert rows[0]["formula"] == "Si"
    assert rows[0]["reference_cif"] == "references/ref_Si.cif"
    assert (dataset_path.parent / rows[0]["reference_cif"]).is_file()
    assert rows[0]["composition"]
    assert rows[0]["structure"]
    assert rows[0]["metadata"]


def test_build_dataset_is_idempotent_for_noncanonical_user_cif(tmp_path: Path) -> None:
    reference_path = tmp_path / "references" / "ref_Si.cif"
    write_cif(reference_path)
    reference_path.write_text(
        "# retained source comment\n" + reference_path.read_text(encoding="utf-8"), encoding="utf-8"
    )
    input_csv = tmp_path / "formulas.csv"
    input_csv.write_text("formula\nSi\n", encoding="utf-8")

    first = build_dataset(input_csv, tmp_path / "dataset", reference_dir=tmp_path / "references")
    second = build_dataset(input_csv, tmp_path / "dataset", reference_dir=tmp_path / "references", overwrite=True)

    assert first == second
    assert load_dataset(second)[0]["formula"] == "Si"


def test_build_dataset_checks_existing_output_before_publishing_references(tmp_path: Path) -> None:
    write_cif(tmp_path / "references" / "ref_Si.cif")
    input_csv = tmp_path / "formulas.csv"
    input_csv.write_text("formula\nSi\n", encoding="utf-8")
    dataset_dir = tmp_path / "dataset"
    dataset_dir.mkdir()
    (dataset_dir / "dataset.csv").write_text("existing\n", encoding="utf-8")

    with pytest.raises(FileExistsError, match="dataset 已存在"):
        build_dataset(input_csv, dataset_dir, reference_dir=tmp_path / "references")

    assert not (dataset_dir / "references").exists()


def test_build_dataset_rejects_unresolved_reference(tmp_path: Path) -> None:
    input_csv = tmp_path / "formulas.csv"
    input_csv.write_text("formula\nSi\n", encoding="utf-8")
    dataset_dir = tmp_path / "dataset"

    with pytest.raises(ValueError, match="reference 不完整"):
        build_dataset(input_csv, dataset_dir)

    assert not dataset_dir.exists()


class FakeSummary:
    def __init__(self, documents):
        self.documents = documents
        self.calls = []

    def search(self, **kwargs):
        self.calls.append(kwargs)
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


def test_build_dataset_uses_lowest_hull_formula_candidate(monkeypatch, tmp_path: Path) -> None:
    structure = Structure(Lattice.cubic(4), ["Si"], [[0, 0, 0]])
    summary = FakeSummary(
        [
            SimpleNamespace(material_id="mp-2", structure=structure, energy_above_hull=0.2),
            SimpleNamespace(material_id="mp-1", structure=structure, energy_above_hull=0.0),
        ]
    )
    FakeMPRester.summary = summary
    monkeypatch.setattr("mp_api.client.MPRester", FakeMPRester)
    input_csv = tmp_path / "formulas.csv"
    input_csv.write_text("formula\nSi\n", encoding="utf-8")

    dataset_path = build_dataset(input_csv, tmp_path / "dataset", from_mp=True, api_key="secret")

    row = load_dataset(dataset_path)[0]
    assert row["material_id"] == "mp-1"
    assert row["reference_cif"] == "references/ref_Si__mp-1.cif"
    assert len(summary.calls) == 1


def test_build_dataset_can_resolve_material_id_without_formula(monkeypatch, tmp_path: Path) -> None:
    structure = Structure(Lattice.cubic(4), ["Si"], [[0, 0, 0]])
    summary = FakeSummary([SimpleNamespace(material_id="mp-1", structure=structure, energy_above_hull=0.0)])
    FakeMPRester.summary = summary
    monkeypatch.setattr("mp_api.client.MPRester", FakeMPRester)
    input_csv = tmp_path / "materials.csv"
    input_csv.write_text("material_id\nmp-1\n", encoding="utf-8")

    row = load_dataset(build_dataset(input_csv, tmp_path / "dataset", from_mp=True, api_key="secret"))[0]

    assert row["formula"] == "Si"
    assert row["material_id"] == "mp-1"
    assert summary.calls[0]["material_ids"] == ["mp-1"]


def test_build_dataset_replaces_non_mp_id_after_formula_fallback(monkeypatch, tmp_path: Path) -> None:
    structure = Structure(Lattice.cubic(4), ["Si"], [[0, 0, 0]])
    FakeMPRester.summary = FakeSummary(
        [SimpleNamespace(material_id="mp-1", structure=structure, energy_above_hull=0.0)]
    )
    monkeypatch.setattr("mp_api.client.MPRester", FakeMPRester)
    input_csv = tmp_path / "materials.csv"
    input_csv.write_text("formula,material_id\nSi,legacy-1\n", encoding="utf-8")

    row = load_dataset(build_dataset(input_csv, tmp_path / "dataset", from_mp=True, api_key="secret"))[0]

    assert row["material_id"] == "mp-1"
    assert row["reference_cif"] == "references/ref_Si__mp-1.cif"


def test_getref_records_invalid_formula_and_continues(monkeypatch, tmp_path: Path) -> None:
    structure = Structure(Lattice.cubic(4), ["Si"], [[0, 0, 0]])
    FakeMPRester.summary = FakeSummary(
        [SimpleNamespace(material_id="mp-1", structure=structure, energy_above_hull=0.0)]
    )
    monkeypatch.setattr("mp_api.client.MPRester", FakeMPRester)
    input_csv = tmp_path / "formulas.csv"
    missing_csv = tmp_path / "missing.csv"
    input_csv.write_text("formula\nnot-a-formula\nSi\n", encoding="utf-8")

    get_mp_references_structure(input_csv, missing_csv=missing_csv, api_key="secret")

    rows = input_csv.read_text(encoding="utf-8").splitlines()
    assert rows[1].endswith(",无")
    assert rows[2].endswith("ref_Si__mp-1.cif")
    assert "not-a-formula" in missing_csv.read_text(encoding="utf-8")

    with input_csv.open(encoding="utf-8", newline="") as handle:
        resolved = list(csv.DictReader(handle))[1]["reference_cif"]
    assert (input_csv.parent / resolved).is_file()


def test_getref_preserves_existing_reference_without_api_key(tmp_path: Path) -> None:
    write_cif(tmp_path / "reference.cif")
    input_csv = tmp_path / "input.csv"
    input_csv.write_text(f"formula,reference_cif\nSi,{tmp_path / 'reference.cif'}\n", encoding="utf-8")

    output = get_mp_references_structure(input_csv)

    assert output == input_csv.resolve()
    assert str(tmp_path / "reference.cif") in input_csv.read_text(encoding="utf-8")


def test_getref_rebases_reference_when_csv_is_moved(tmp_path: Path) -> None:
    write_cif(tmp_path / "reference.cif")
    input_csv = tmp_path / "input.csv"
    output_csv = tmp_path / "out" / "input.csv"
    input_csv.write_text(f"formula,reference_cif\nSi,{tmp_path / 'reference.cif'}\n", encoding="utf-8")

    get_mp_references_structure(input_csv, output_csv=output_csv)

    row = output_csv.read_text(encoding="utf-8").splitlines()[1]
    assert row.endswith("../reference.cif")
