"""Explicit opt-in against the immutable eight-candidate 3.1 baseline; no model or relaxation."""

import json
import os
import re
from pathlib import Path

import numpy as np
from pymatgen.core import Structure
import pytest

from cryoxplorer.generation.tcsp import export_candidates
from cryoxplorer.records import digest


@pytest.mark.skipif(os.environ.get("CRYOX_RUN_TCSP_EXPORT_INTEGRATION") != "1",
                    reason="Requires explicit opt-in to read the TCSP baseline")
def test_baseline_cells_roundtrip_and_optional_metadata(tmp_path):
    from ase.io import read
    from pymatgen.io.ase import AseAtomsAdaptor

    baseline = Path(__file__).resolve().parents[2] / "reports/modulu_spilit/baselines/SrTiO3-topn1-20261105"
    if not (baseline / "manifest.json").is_file():
        pytest.skip("Requires the local 3.1 TCSP candidate baseline")
    rows = json.loads((baseline / "manifest.json").read_text())["candidates"]
    assert len(rows) == 8
    candidates = []
    for row in rows:
        path = baseline / row["cif_path"]
        assert digest(path) == row["cif_sha256"]
        candidates.append({"structure": Structure.from_file(path), "metadata": row})
    plain = export_candidates(candidates, tmp_path / "plain")
    extra = export_candidates(candidates, tmp_path / "extra", save_metadata=True)
    assert plain == sorted(plain) and extra == sorted(extra)
    assert all(re.fullmatch(rf"SrTiO3-\d{{6}}-\d{{6}}-{i:04d}-[0-9a-f]{{6}}\.cell", path.name)
               for i, path in enumerate(plain, 1))
    assert len(list((tmp_path / "plain").iterdir())) == 8
    assert len(list((tmp_path / "extra").iterdir())) == 16
    for item, a, b in zip(candidates, plain, extra):
        assert a.read_bytes() == b.read_bytes()
        assert json.loads(b.with_suffix(".json").read_text())["cell_file"] == b.name
        structure = item["structure"]
        actual = AseAtomsAdaptor.get_structure(read(a, format="castep-cell",
                                                  calculator_args={"keyword_tolerance": 3}))
        assert actual.species == structure.species and actual.composition == structure.composition
        np.testing.assert_allclose(actual.lattice.matrix, structure.lattice.matrix, rtol=0, atol=1e-8)
        delta = actual.frac_coords - structure.frac_coords
        np.testing.assert_allclose(delta - np.rint(delta), 0, rtol=0, atol=1e-8)


@pytest.mark.skipif(os.environ.get("CRYOX_RUN_AP_INTEGRATION") != "1",
                    reason="Requires explicit opt-in for native AP/ASE relaxation")
def test_named_tcsp_cell_native_relaxation_preserves_identity(tmp_path):
    import shutil

    from cryoxplorer.execution import execute_local
    from cryoxplorer.records import artifact_path, candidate_records
    from cryoxplorer.relaxation.config import DEFAULT_MODEL_PATH, get_relaxation_config
    from cryoxplorer.workflow import RunOptions, prepare_run

    executable = os.environ.get("CRYOX_AP", "ap")
    if shutil.which(executable) is None or not DEFAULT_MODEL_PATH.is_file():
        pytest.skip("Requires AP and a local model checkpoint")
    baseline = Path(__file__).resolve().parents[2] / "reports/modulu_spilit/baselines/SrTiO3-topn1-20261105"
    entry = json.loads((baseline / "manifest.json").read_text())["candidates"][0]
    structure = Structure.from_file(baseline / entry["cif_path"])
    cell, = export_candidates([{"structure": structure}], tmp_path / "input/SrTiO3/generation")
    root = prepare_run(tmp_path / "run", get_relaxation_config("ase", max_iterations=2), RunOptions(1, 1, 90),
                       formulas=["SrTiO3"], input_candidates=tmp_path / "input", ap_executable=executable,
                       output_dir=tmp_path / "output")
    execute_local(root)
    row, = candidate_records(root / "SrTiO3")
    assert row["status"] in {"CONVERGED", "NONCONVERGED"}
    assert row["candidate_id"] == row["native_id"] == cell.stem
    assert artifact_path(root / "SrTiO3", row["input_path"]).read_bytes() == cell.read_bytes()
    assert artifact_path(root / "SrTiO3", row["result_path"]).name == cell.stem + ".res"
