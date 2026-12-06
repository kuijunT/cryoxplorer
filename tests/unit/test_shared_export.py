"""Byte-for-byte regression against the pre-P1 TCSP exporter, not a rewritten converter."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pymatgen.core import Structure

from cryoxplorer.generation import export
from cryoxplorer.generation.tcsp.export import export_candidates as legacy_export


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("metadata", [False, True])
def test_pre_p1_cell_and_metadata_bytes(tmp_path, monkeypatch, legacy, metadata):
    fixture = Path(__file__).resolve().parents[1] / "fixtures/generation-export"
    inputs = json.loads((fixture / "inputs.json").read_text())
    candidates = [{"structure": Structure.from_dict(row["structure"]), "metadata": row["metadata"]} for row in inputs]
    monkeypatch.setattr(export, "strftime", lambda fmt: "261117-120000")
    monkeypatch.setattr(export, "uuid4", lambda: SimpleNamespace(hex="abcdef" * 6))
    assert legacy_export is export.export_candidates
    paths = (legacy_export if legacy else export.export_candidates)(
        candidates, tmp_path / "export", save_metadata=metadata
    )
    assert [p.name for p in paths] == sorted(p.name for p in (fixture / "expected").glob("*.cell"))
    for path in paths:
        assert path.read_bytes() == (fixture / "expected" / path.name).read_bytes()
        if metadata:
            sidecar = path.with_suffix(".json")
            assert sidecar.read_bytes() == (fixture / "expected" / sidecar.name).read_bytes()
    assert len(list((tmp_path / "export").iterdir())) == len(paths) * (2 if metadata else 1)
