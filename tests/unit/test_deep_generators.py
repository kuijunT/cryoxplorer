"""Public preflight requirements for external-only finite generators."""

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from cryoxplorer.generation import deep_resources, registry, runtime
from cryoxplorer.records import digest
from cryoxplorer.workflow import verify_assets


def test_reference_adapters_in_checkout_target_and_prefix(tmp_path, monkeypatch):
    for name in ("cryox_cells.py", "cryox_mattergen.py", "cryox_crystalflow.py"):
        original = Path(__file__).resolve().parents[2] / "external/generators" / name
        assert (deep_resources.EXTERNAL / name).read_bytes() == original.read_bytes()

    packages = tmp_path / "lib/python3.12/site-packages"
    monkeypatch.setattr(deep_resources, "__file__", str(packages / "cryoxplorer/generation/deep_resources.py"))
    dist = SimpleNamespace(files=[], locate_file=lambda entry: packages / entry)
    monkeypatch.setattr(deep_resources, "distribution", lambda _: dist)
    with pytest.raises(FileNotFoundError, match="reference sources"):
        deep_resources._adapter_sources()
    dist.files.append(Path("../../../share/cryoxplorer/generators/cryox_cells.py"))
    assert deep_resources._adapter_sources() == tmp_path / "share/cryoxplorer/generators"
    local = packages / "share/cryoxplorer/generators"
    local.mkdir(parents=True)
    assert deep_resources._adapter_sources() == local


@pytest.mark.parametrize("project,package", [("mattergen", "mattergen"), ("crystalflow", "diffcsp")])
def test_source_changes_recorded_without_model_noise(tmp_path, project, package):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], text=True).strip()

    git("init", "--quiet")
    source = tmp_path / package
    source.mkdir()
    tracked = source / "sampler.py"
    tracked.write_text("original = True\n")
    git("add", package)
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
    commit = git("rev-parse", "HEAD")
    environment = tmp_path / "environment.json"
    environment.write_text('{"versions": {}}')
    config = {
        "source_root": str(tmp_path),
        "model_dir": str(tmp_path / "weights"),
        "environment_file": str(environment),
        "seed": 1,
    }
    defaults = {"ode_steps": 10} if project == "crystalflow" else {}

    def read_config():
        return deep_resources.normalize(
            config, tmp_path / "config.yaml", {}, project=project, commit=commit, defaults=defaults
        )

    assert read_config()["source_changes"] == {}
    (tmp_path / "weights").mkdir()
    (tmp_path / "weights/model.py").touch()
    tracked.write_text("original = False\n")
    (source / "new sampler.py").touch()
    (source / "weights.ckpt").touch()
    info = read_config()
    assert info["source_commit"] == commit
    assert info["source_changes"] == {f"{package}/sampler.py": " M", f"{package}/new sampler.py": "??"}
    record = {
        "spec": {
            "generator_config": info,
            "relaxation": {"omp_num_threads": 1, "mkl_num_threads": 1},
            "model_hashes": {},
            "generator_assets": {str(tracked): digest(tracked)},
            "seed_sha256": None,
            "sources": [],
        }
    }
    verify_assets(tmp_path, record)
    tracked.write_text("original = True\n")
    with pytest.raises(ValueError, match="Generator resource changed"):
        verify_assets(tmp_path, record)


@pytest.mark.parametrize("project,filename", [("mattergen", "config.yaml"), ("crystalflow", "hparams.yaml")])
@pytest.mark.parametrize("contents", ["", "[invalid]", "{model: []}"])
def test_external_model_config_requires_expected_mapping(tmp_path, monkeypatch, project, filename, contents):
    from cryoxplorer.generation import crystalflow, mattergen

    model = tmp_path / "mattergen_base"
    model.mkdir()
    (model / filename).write_text(contents)
    monkeypatch.setattr(
        deep_resources,
        "normalize",
        lambda *a, **k: {
            "model_dir": str(model),
            "diffusion_guidance_factor": 2.0,
        },
    )
    adapter = mattergen if project == "mattergen" else crystalflow
    with pytest.raises(ValueError, match=f"Invalid {project} model configuration"):
        adapter.normalize_config({}, tmp_path / "config.yaml", {})


@pytest.mark.parametrize("task,reason", [(True, "external Python"), (False, "formula")])
def test_external_only_requirements(monkeypatch, task, reason):
    monkeypatch.setitem(
        registry.GENERATORS,
        "deep-probe",
        SimpleNamespace(requires_external_python=True, modes=("unconditional",), devices=("cpu",)),
    )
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
    import cryox_cells
    import cryox_mattergen

    monkeypatch.setattr(cryox_mattergen, "verify", lambda *args: None)
    return cryox_cells, cryox_mattergen


def test_external_cell_matches_core_export(external, tmp_path):
    import numpy as np
    from ase.io import read
    from pymatgen.core import Lattice, Structure

    from cryoxplorer.generation.export import export_candidates

    structure = Structure(Lattice.cubic(4), ["Li", "Li", "O"], [[0, 0, 0], [0.5, 0.5, 0.5], [0.2, 0.3, 0.4]])
    work = tmp_path / "external"
    work.mkdir()
    cell = external[0].export([structure], work, 1, [])["cells"][0]
    (core,) = export_candidates([{"structure": structure}], tmp_path / "core")
    a, b = [read(p, calculator_args={"keyword_tolerance": 3}) for p in [cell, core]]
    assert a.get_chemical_symbols() == b.get_chemical_symbols()
    assert np.allclose(a.cell.array, b.cell.array, rtol=0, atol=1e-8)
    assert np.allclose(a.get_scaled_positions(), b.get_scaled_positions(), rtol=0, atol=1e-8)


@pytest.mark.parametrize("count", [None, 1, 3, 4])
def test_mattergen_batch_sizes_and_independent_seeds(external, tmp_path, monkeypatch, count):
    from pymatgen.core import Lattice, Structure

    calls = []
    structure = Structure(Lattice.cubic(4), ["Li"], [[0, 0, 0]])

    def generate(**kwargs):
        calls.append(kwargs)
        return [structure] * (kwargs["batch_size"] * kwargs["num_batches"])

    monkeypatch.setitem(sys.modules, "mattergen.scripts.generate", SimpleNamespace(main=generate))
    config = {"sampling_batch_size": 2, "seed": 2718, "model_dir": "unused"}
    result = external[1].prepare_task(
        {"generation_mode": "unconditional", "conditions": {}}, None, tmp_path, config, count
    )
    assert len(result["cells"]) == result["generated_count"] == (count or 1)
    if count == 3:
        assert [(x["batch_size"], x["num_batches"], x["seed"]) for x in calls] == [(2, 1, 2718), (1, 1, 2719)]
    assert all(x["record_trajectories"] is False for x in calls)


def test_partial_and_empty_export_are_audited(external, tmp_path):
    from pymatgen.core import Lattice, Structure

    structure = Structure(Lattice.cubic(4), ["Li"], [[0, 0, 0]])
    result = external[0].export([structure, None, structure], tmp_path, 3, [])
    assert len(result["cells"]) == 2 and result["generated_count"] == 3
    assert result["candidate_errors"][0]["sample_index"] == 2
    work = tmp_path / "empty"
    work.mkdir()
    with pytest.raises(ValueError, match="No exportable"):
        external[0].export([None], work, 1, [])
