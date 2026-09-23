from __future__ import annotations

from types import SimpleNamespace

from pymatgen.core import Lattice, Structure

from scripts.download_mp_references import download_mp_references


class FakeSummary:
    def __init__(self, documents):
        self.documents = documents
        self.calls = []

    def search(self, **kwargs):
        self.calls.append(kwargs)
        if "material_ids" in kwargs:
            requested = set(kwargs["material_ids"])
            return [document for document in self.documents if str(document.material_id) in requested]
        requested = set(kwargs["formula"])
        return [
            document for document in self.documents
            if document.structure.composition.reduced_formula in requested
        ]


class FakeMPRester:
    summary = None

    def __init__(self, api_key, timeout):
        self.materials = SimpleNamespace(summary=self.summary)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None


def document(material_id: str, formula: str, energy_above_hull: float, lattice: float = 4.0):
    structure = Structure(Lattice.cubic(lattice), [formula], [[0, 0, 0]])
    return SimpleNamespace(
        material_id=material_id, structure=structure, energy_above_hull=energy_above_hull
    )


def install_fake_mp(monkeypatch, documents):
    FakeMPRester.summary = FakeSummary(documents)
    monkeypatch.setattr("mp_api.client.MPRester", FakeMPRester)
    return FakeMPRester.summary


def test_downloads_exact_material_id_and_is_idempotent(monkeypatch, tmp_path) -> None:
    summary = install_fake_mp(monkeypatch, [document("mp-1", "Si", 0.1)])
    csv_path = tmp_path / "benchmark.csv"
    csv_path.write_text("formula,material_id\nSi,mp-1\n", encoding="utf-8")
    output_dir = tmp_path / "references"

    missing_csv = output_dir / "missing.csv"
    outputs = download_mp_references(csv_path, output_dir, "secret", missing_csv=missing_csv)
    repeated = download_mp_references(csv_path, output_dir, "secret", missing_csv=missing_csv)

    assert outputs == repeated
    assert outputs["Si"].name == "Si__mp-1.cif"
    assert outputs["Si"].is_file()
    assert summary.calls[0]["material_ids"] == ["mp-1"]
    assert missing_csv.read_text(encoding="utf-8").splitlines() == [
        "formula,material_id,reason"
    ]
    assert "reference_cif" in csv_path.read_text(encoding="utf-8")


def test_formula_fallback_selects_lowest_energy_above_hull(monkeypatch, tmp_path) -> None:
    install_fake_mp(monkeypatch, [document("mp-2", "Si", 0.2), document("mp-1", "Si", 0.0)])
    csv_path = tmp_path / "benchmark.csv"
    csv_path.write_text("formula\nSi\n", encoding="utf-8")

    outputs = download_mp_references(csv_path, tmp_path / "references", "secret", missing_csv=tmp_path / "missing.csv")

    assert outputs["Si"].name == "Si__mp-1.cif"


def test_exact_material_id_mismatch_is_recorded_and_does_not_abort(monkeypatch, tmp_path) -> None:
    install_fake_mp(monkeypatch, [document("mp-1", "Ge", 0.0)])
    csv_path = tmp_path / "benchmark.csv"
    csv_path.write_text("formula,material_id\nSi,mp-1\n", encoding="utf-8")

    output_dir = tmp_path / "references"
    outputs = download_mp_references(csv_path, output_dir, "secret", missing_csv=output_dir / "missing.csv")

    assert outputs == {}
    assert "Si,mp-1,MP 中没有有效结构或组成不匹配" in (output_dir / "missing.csv").read_text(encoding="utf-8")


def test_downloads_valid_rows_and_records_missing_rows_together(monkeypatch, tmp_path) -> None:
    install_fake_mp(monkeypatch, [document("mp-1", "Si", 0.0)])
    csv_path = tmp_path / "benchmark.csv"
    csv_path.write_text("formula,material_id\nSi,mp-1\nGe,mp-2\n", encoding="utf-8")
    output_dir = tmp_path / "references"

    outputs = download_mp_references(csv_path, output_dir, "secret", missing_csv=output_dir / "missing.csv")

    assert list(outputs) == ["Si"]
    assert outputs["Si"].is_file()
    assert "Ge,mp-2,MP 中没有有效结构或组成不匹配" in (output_dir / "missing.csv").read_text(encoding="utf-8")


def test_default_only_writes_annotated_csv_and_marks_missing_as_unavailable(monkeypatch, tmp_path) -> None:
    install_fake_mp(monkeypatch, [document("mp-1", "Si", 0.0)])
    csv_path = tmp_path / "benchmark.csv"
    csv_path.write_text("formula,material_id\nSi,mp-1\nGe,mp-2\n", encoding="utf-8")

    outputs = download_mp_references(csv_path, api_key="secret")

    assert outputs == {}
    rows = csv_path.read_text(encoding="utf-8").splitlines()
    assert rows[0] == "formula,material_id,reference_cif"
    assert rows[1].endswith(",无")
    assert rows[2].endswith(",无")
    assert not (tmp_path / "missing.csv").exists()


def test_output_dir_populates_reference_cif_paths(monkeypatch, tmp_path) -> None:
    install_fake_mp(monkeypatch, [document("mp-1", "Si", 0.0)])
    csv_path = tmp_path / "benchmark.csv"
    csv_path.write_text("formula,material_id\nSi,mp-1\n", encoding="utf-8")
    output_dir = tmp_path / "references"

    download_mp_references(csv_path, output_dir, "secret")

    row = csv_path.read_text(encoding="utf-8").splitlines()[1]
    assert str(output_dir / "Si__mp-1.cif") in row
