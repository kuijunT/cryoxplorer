"""Public preflight requirements for external-only finite generators."""
from types import SimpleNamespace
from pathlib import Path
import sys

import pytest

from cryoxplorer.generation import registry, runtime


@pytest.mark.parametrize("task,reason", [(True, "external Python"), (False, "formula")])
def test_external_only_requirements(monkeypatch, task, reason):
    monkeypatch.setitem(registry.GENERATORS, "deep-probe", SimpleNamespace(
        requires_external_python=True, modes=("unconditional",), devices=("cpu",)))
    spec = {"mode": "generate", "generator": "deep-probe", "generator_config": {}, "generation_kind": "candidates"}
    if task:
        spec["tasks"] = {"x": {}}
    with pytest.raises(ValueError, match=reason):
        runtime.validate_configuration(spec)


def test_replay_skips_external_requirements():
    runtime.validate_configuration({"mode": "replay"})


def test_core_modes_and_full_counts(tmp_path):
    from cryoxplorer.generation import crystalflow, mattergen
    cfg = {"predict_types": False}
    assert crystalflow.normalize_conditions("formula", {"formula": "Na4Cl4"}, cfg) == {"formula": "Na4Cl4"}
    with pytest.raises(ValueError, match="full crystal-cell"):
        crystalflow.validate_candidate("formula", {"formula": "Na4Cl4"}, {"composition": {"Na": 1, "Cl": 1}})
    with pytest.raises(ValueError, match="checkpoint"):
        crystalflow.normalize_conditions("formula", {"formula": "Na4Cl4"}, {"predict_types": True})
    with pytest.raises(ValueError, match="element set"):
        mattergen.validate_candidate("chemical_system", {"elements": ["Li", "O"]}, {"composition": {"Li": 1}})
    mattergen.validate_candidate("chemical_system", {"elements": ["Li", "O"]}, {"composition": {"Li": 2, "O": 1}})


@pytest.fixture
def external(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "external/generators"))
    import cryox_cells, cryox_mattergen
    monkeypatch.setattr(cryox_mattergen, "verify", lambda *args: None)
    return cryox_cells, cryox_mattergen


def test_external_cell_matches_core_export(external, tmp_path):
    import numpy as np
    from pymatgen.core import Structure, Lattice
    from ase.io import read
    from cryoxplorer.generation.export import export_candidates
    structure = Structure(Lattice.cubic(4), ["Li", "Li", "O"], [[0, 0, 0], [.5, .5, .5], [.2, .3, .4]])
    work = tmp_path / "external"
    work.mkdir()
    cell = external[0].export([structure], work, 1, [])["cells"][0]
    core, = export_candidates([{"structure": structure}], tmp_path / "core")
    a, b = [read(p, calculator_args={"keyword_tolerance": 3}) for p in [cell, core]]
    assert a.get_chemical_symbols() == b.get_chemical_symbols()
    assert np.allclose(a.cell.array, b.cell.array, rtol=0, atol=1e-8)
    assert np.allclose(a.get_scaled_positions(), b.get_scaled_positions(), rtol=0, atol=1e-8)


@pytest.mark.parametrize("count", [None, 1, 3, 4])
def test_mattergen_batch_sizes_and_independent_seeds(external, tmp_path, monkeypatch, count):
    from pymatgen.core import Structure, Lattice
    calls = []
    structure = Structure(Lattice.cubic(4), ["Li"], [[0, 0, 0]])
    def generate(**kwargs):
        calls.append(kwargs)
        return [structure] * (kwargs["batch_size"] * kwargs["num_batches"])
    monkeypatch.setitem(sys.modules, "mattergen.scripts.generate", SimpleNamespace(main=generate))
    config = {"sampling_batch_size": 2, "seed": 2718, "model_dir": "unused"}
    result = external[1].prepare_task({"generation_mode": "unconditional", "conditions": {}},
                                      None, tmp_path, config, count)
    assert len(result["cells"]) == result["generated_count"] == (count or 1)
    if count == 3:
        assert [(x["batch_size"], x["num_batches"], x["seed"]) for x in calls] == [(2, 1, 2718), (1, 1, 2719)]
    assert all(x["record_trajectories"] is False for x in calls)


def test_partial_and_empty_export_are_audited(external, tmp_path):
    from pymatgen.core import Structure, Lattice
    structure = Structure(Lattice.cubic(4), ["Li"], [[0, 0, 0]])
    result = external[0].export([structure, None, structure], tmp_path, 3, [])
    assert len(result["cells"]) == 2 and result["generated_count"] == 3
    assert result["candidate_errors"][0]["sample_index"] == 2
    work = tmp_path / "empty"
    work.mkdir()
    with pytest.raises(ValueError, match="No exportable"):
        external[0].export([None], work, 1, [])
