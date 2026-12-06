"""Explicit real BERTOS/TCSP inference against 3.1, followed by Mock AP (no physical relaxation)."""

import importlib.util
import json
import os
import re
from pathlib import Path

import numpy as np
import pytest
import yaml
from pymatgen.core import Structure

from cryoxplorer import cli
from cryoxplorer.records import artifact_path, candidate_records, digest, read_run


@pytest.mark.skipif(
    os.environ.get("CRYOX_RUN_TCSP_WORKFLOW_INTEGRATION") != "1",
    reason="Requires explicit opt-in for local TCSP model/database inference",
)
def test_real_tcsp_cli_baseline_mock_workflow(tmp_path, monkeypatch):
    from ase.io import read
    from pymatgen.io.ase import AseAtomsAdaptor

    project = Path(__file__).resolve().parents[2]
    baseline = project / "reports/modulu_spilit/baselines/SrTiO3-topn1-20261105"
    manifest = json.loads((baseline / "manifest.json").read_text())
    for line in (baseline / "checksums.sha256").read_text().splitlines():
        expected, name = line.split("  ", 1)
        assert digest(baseline / name) == expected
    # Reuse the existing disposable AP fixture, without duplicating its executable implementation.
    spec = importlib.util.spec_from_file_location("unit_ap_fixture", project / "tests/unit/conftest.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tools = tmp_path / "tools"
    tools.mkdir()
    executable, calls = module.fake_ap.__wrapped__(tools, monkeypatch)
    monkeypatch.setenv("FAKE_PARSE_CELL", "1")
    snapshots, modes = [], []
    for save_metadata, chunk in ((False, 3), (True, 5)):
        label = "metadata" if save_metadata else "default"
        root, output = tmp_path / f"run-{label}", tmp_path / f"structures-{label}"
        extra = []
        if save_metadata:
            config = tmp_path / "custom.yaml"
            config.write_text(yaml.safe_dump({"resource_root": "/home/taokuijun/packages/TCSP", "save_metadata": True}))
            extra = ["--generator-config", str(config)]
        assert (
            cli.main(
                [
                    "run",
                    "--generator",
                    "tcsp",
                    "--topn",
                    "1",
                    *extra,
                    "--formula",
                    "SrTiO3",
                    "--num-structures",
                    "20",
                    "--chunk-size",
                    str(chunk),
                    "--backend",
                    "ase",
                    "--calculator",
                    "ase:fake",
                    "--no-progress",
                    "--run-dir",
                    str(root),
                    "--output-dir",
                    str(output),
                    "--ap-executable",
                    str(executable),
                ]
            )
            == 0
        )
        rows = candidate_records(root / "SrTiO3")
        assert len(rows) == 8
        assert all(
            re.fullmatch(rf"SrTiO3-\d{{6}}-\d{{6}}-{i:04d}-[0-9a-f]{{6}}", row["candidate_id"])
            for i, row in enumerate(rows, 1)
        )
        assert [row["candidate_id"] for row in rows] == sorted(row["candidate_id"] for row in rows)
        assert all(r["status"] == "CONVERGED" and r["atom_count"] == 5 for r in rows)  # Mock only
        errors, cells = [], []
        for row, expected in zip(rows, manifest["candidates"]):
            path = artifact_path(root / "SrTiO3", row["input_path"])
            source = baseline / expected["cif_path"]
            assert digest(source) == expected["cif_sha256"]
            original = Structure.from_file(source)
            actual = AseAtomsAdaptor.get_structure(
                read(path, format="castep-cell", calculator_args={"keyword_tolerance": 3})
            )
            assert actual.species == original.species and actual.composition == original.composition
            lattice = float(np.max(np.abs(actual.lattice.matrix - original.lattice.matrix)))
            delta = actual.frac_coords - original.frac_coords
            fractional = float(np.max(np.abs(delta - np.rint(delta))))
            assert lattice < 1e-8 and fractional < 1e-8
            cells.append(path.read_bytes())
            errors.append(
                {
                    "candidate_id": row["candidate_id"],
                    "baseline_template_id": expected["template_id"],
                    "lattice_delta": lattice,
                    "periodic_fractional_delta": fractional,
                    "input_sha256": row["input_sha256"],
                }
            )
            if save_metadata:
                sidecar = root / "SrTiO3/.prepared/candidates" / (row["candidate_id"] + ".json")
                metadata = json.loads(sidecar.read_text())["metadata"]
                for key in ("candidate_order", "template_id", "template_formula", "applied_template_to_query_pairs"):
                    assert metadata[key] == expected[key]
                assert abs(metadata["replacement_score"] - expected["replacement_score"]) < 1e-12
        generation = root / "SrTiO3/generation.log"
        before = generation.read_bytes()
        assert before.count(b'"event": "ap_start"') == 1
        assert cli.main(["resume", str(root), "--no-progress"]) == 0
        assert generation.read_bytes() == before
        assert not (root / "inputs/seed.cell").exists()
        assert read_run(root)["spec"]["generator_config"]["topn"] == 1
        snapshots.append(cells)
        modes.append(
            {
                "save_metadata": save_metadata,
                "chunk_size": chunk,
                "candidates": errors,
                "run": str(root),
                "relaxation": "Mock AP, not physical convergence",
            }
        )
    assert snapshots[0] == snapshots[1]
    assert {json.loads(line)["operation"] for line in calls.read_text().splitlines()} == {"relax"}
    (tmp_path / "verification.json").write_text(json.dumps({"all_passed": True, "modes": modes}, indent=2) + "\n")
