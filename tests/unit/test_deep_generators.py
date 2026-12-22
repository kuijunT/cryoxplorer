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


@pytest.mark.parametrize("mode", ["chemical_system", "unconditional"])
def test_diffusion_controls_use_only_fixed_sampler_paths(external, monkeypatch, mode, tmp_path):
    calls = []

    def sample(**kwargs):
        calls.append(kwargs)
        return [None]

    monkeypatch.setitem(sys.modules, "mattergen.scripts.generate", SimpleNamespace(main=sample))
    adapter = external[1]
    monkeypatch.setattr(adapter, "export", lambda *args: None)
    params = {
        "n_steps_corrector": 2,
        "position_snr": 0.33,
        "cell_snr": 0.11,
        "position_max_step_size": 500,
        "cell_max_step_size": 900.5,
        "diffusion_guidance_factor": 1.8,
        "seed": 1234,
        "sampling_batch_size": 1,
        "model_dir": "fixture",
    }
    task = {"generation_mode": mode, "conditions": {"elements": ["Li", "O"]}}
    adapter.prepare_task(task, None, tmp_path, params)
    assert calls[0]["sampling_config_overrides"] == [
        "sampler_partial.n_steps_corrector=2",
        "sampler_partial.corrector_partials.pos.snr=0.33",
        "sampler_partial.corrector_partials.pos.max_step_size=500.0",
        "sampler_partial.corrector_partials.cell.snr=0.11",
        "sampler_partial.corrector_partials.cell.max_step_size=900.5",
    ]
    assert ("diffusion_guidance_factor" in calls[0]) == (mode == "chemical_system")
    for key, value in [
        ("n_steps_corrector", -1),
        ("position_max_step_size", "1,2"),
        ("cell_max_step_size", False),
        ("position_snr", "1,2"),
        ("cell_snr", float("nan")),
        ("cell_snr", 10**400),
    ]:
        with pytest.raises(ValueError, match=key):
            adapter.prepare_task(task, None, tmp_path, params | {key: value})
    assert len(calls) == 1


@pytest.mark.parametrize("predict", [True, False])
def test_flow_annealing_by_checkpoint(external, predict, monkeypatch, tmp_path):
    import cryox_crystalflow

    from cryoxplorer.generation import crystalflow

    root = tmp_path / "model"
    root.mkdir()
    (root / "hparams.yaml").write_text(f"model: {{decoder: {{pred_type: {predict}}}}}")
    monkeypatch.setattr(
        deep_resources, "normalize", lambda data, *args, **kwargs: {"model_dir": str(root), "ode_steps": 50, **data}
    )
    original = crystalflow.normalize_config({}, tmp_path / "generator.yaml", {})
    options = cryox_crystalflow._sample_options(original)
    assert options["N"] == 50 and options["step_lr"] == 0.02
    assert options["anneal_coords"] is not predict
    assert options["anneal_slope"] == (0 if predict else 5)
    assert ("return_traj" in options) is not predict
    overrides = {"anneal_lattice": True, "anneal_coords": True, "anneal_slope": 3.2, "anneal_offset": 0.4}
    updated = crystalflow.normalize_config(overrides, tmp_path / "generator.yaml", {})
    assert overrides.items() <= cryox_crystalflow._sample_options(updated).items()
    for key, value in [
        ("anneal_coords", 1),
        ("anneal_lattice", "true"),
        ("anneal_offset", 1.1),
        ("anneal_slope", -2),
        ("anneal_slope", 10**400),
    ]:
        with pytest.raises(ValueError, match=key):
            crystalflow.normalize_config({key: value}, tmp_path / "generator.yaml", {})


@pytest.mark.parametrize("predict", [False, True])
def test_flow_native_sampler_receives_conditions_and_typed_controls(external, tmp_path, monkeypatch, predict):
    from contextlib import nullcontext

    import cryox_crystalflow as adapter
    import numpy as np

    calls = []
    model = SimpleNamespace(
        pred_type=predict,
        state_dict=lambda: {},
        lattice_scaler=True,
        scalers=True,
        scaler=True,
        to=lambda device: None,
    )

    def diffusion(loader, selected, **kwargs):
        assert selected is model
        calls.append((loader, kwargs))
        return (None,) * 6

    fake = SimpleNamespace(
        diffusion=diffusion,
        SampleDataset=lambda condition, total, options: (condition, total),
        get_pymatgen=lambda x: x,
    )
    torch = SimpleNamespace(
        cuda=SimpleNamespace(manual_seed_all=lambda seed: None),
        no_grad=nullcontext,
        manual_seed=lambda seed: None,
    )
    modules = {
        "sample": fake,
        "generation": fake,
        "torch": torch,
        "torch_geometric.loader": SimpleNamespace(DataLoader=lambda dataset, batch_size: (dataset, batch_size)),
        "eval_utils": SimpleNamespace(
            load_model=lambda *args, **kwargs: (model, None, None), get_crystals_list=lambda *args: [None]
        ),
        "chemparse": SimpleNamespace(parse_formula=lambda value: {"Na": 4, "Cl": 4}),
    }
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path))
    monkeypatch.setattr(adapter.random, "seed", lambda seed: None)
    monkeypatch.setattr(np.random, "seed", lambda seed: None)
    monkeypatch.setattr(adapter, "verify", lambda *args: None)
    monkeypatch.setattr(adapter, "export", lambda rows, *args: rows)
    monkeypatch.setitem(adapter._STATE_DIGESTS, "DNG-mp-20" if predict else "CSP-mp-20", adapter._state_digest({}))
    (tmp_path / "model.ckpt").touch()
    controls = {"anneal_coords": False, "anneal_lattice": True, "anneal_slope": 2.5, "anneal_offset": 0.15}
    config = {
        "source_root": str(tmp_path),
        "model_dir": str(tmp_path),
        "predict_types": predict,
        "seed": 123,
        "ode_steps": 40,
        "sampling_batch_size": 1,
        **controls,
    }
    request = {"generation_mode": "unconditional" if predict else "formula"}
    request["conditions"] = {} if predict else {"formula": "Na4Cl4"}
    adapter.prepare_task(request, None, tmp_path, config)
    expected = {"N": 40, "step_lr": 0.025, **controls}
    if not predict:
        expected["return_traj"] = False
    assert calls == [((("mp_20" if predict else "Na4Cl4", 1), 1), expected)]


def test_mattergen_joint_sampling_and_trajectory_offsets(external, monkeypatch, tmp_path):
    from zipfile import ZipFile

    adapter = external[1]
    calls = []

    def sample(**kwargs):
        assert kwargs["record_trajectories"] is True
        assert kwargs["diffusion_guidance_factor"] == 1.25
        assert kwargs["properties_to_condition_on"] == {"chemical_system": "Li-O", "energy_above_hull": 0.05}
        assert "sampler_partial.n_steps_corrector=0" in kwargs["sampling_config_overrides"]
        output = Path(kwargs["output_path"])
        output.mkdir()
        count = kwargs["batch_size"] * kwargs["num_batches"]
        with ZipFile(output / "generated_trajectories.zip", "w") as archive:
            for i in range(count):
                calls.append((kwargs["seed"], i))
                archive.writestr(f"gen_{i}.extxyz", str(len(calls)))
        return [None] * count

    monkeypatch.setattr(adapter, "export", lambda rows, *args: rows)
    monkeypatch.setitem(sys.modules, "mattergen.scripts.generate", SimpleNamespace(main=sample))
    config = {
        "seed": 2**32 - 1,
        "sampling_batch_size": 2,
        "diffusion_guidance_factor": 1.25,
        "model_dir": "fixture",
        "n_steps_corrector": 0,
        "record_trajectories": True,
    }
    conditions = {"elements": ["Li", "O"], "energy_above_hull": 0.05}
    task = {"generation_mode": "property", "conditions": conditions}
    assert len(adapter.prepare_task(task, None, tmp_path, config, 5)) == 5
    assert task["conditions"]["elements"] == ["Li", "O"]
    assert calls[-1] == (0, 0)
    trajectories = sorted((tmp_path / "generation-trajectories").iterdir())
    assert [p.name for p in trajectories] == [f"sample-{i:06d}.extxyz" for i in range(1, 6)]
    assert [int(p.read_text()) for p in trajectories] == [1, 2, 3, 4, 5]
    assert not list(tmp_path.rglob("*.zip"))


@pytest.mark.parametrize("predict", [True, False])
def test_flow_guidance_uses_the_matching_scaler_and_sampler(external, predict):
    import cryox_crystalflow as adapter

    key, value = ("formation_energy_per_atom", -2) if predict else ("pressure", 10)
    cfg = SimpleNamespace(data=SimpleNamespace(properties=["other", key]))
    scaled = SimpleNamespace(numel=lambda: 1, isfinite=lambda: SimpleNamespace(all=lambda: True))
    calls = []
    target = SimpleNamespace(transform=lambda x: calls.append(x) or scaled)
    model = SimpleNamespace(cond_emb=SimpleNamespace(cond_keys=[key]), scalers=[None, target])
    task = {"generation_mode": "property", "conditions": {key: value}}
    if not predict:
        task["conditions"]["formula"] = "Si3O6"
    assert adapter._scaled_targets(task, model, cfg) == {key: scaled}
    assert calls == [value]
    options = adapter._sample_options(
        {
            "predict_types": predict,
            "ode_steps": 2,
            "step_lr": 0.4,
            "guide_factor": 1.2,
            "anneal_type": predict,
            "anneal_lattice": True,
            "anneal_slope": 2.4,
            "anneal_offset": 0.2,
        }
    )
    assert options["N"] == 2 and options["step_lr"] == 0.4
    assert options["guide_factor"] == 1.2 and options.get("anneal_type", False) == predict
    assert options["anneal_lattice"] and options["anneal_slope"] == 2.4 and options["anneal_offset"] == 0.2
    scaled.numel = lambda: 2
    with pytest.raises(ValueError, match="Invalid normalized"):
        adapter._scaled_targets(task, model, cfg)
    model.cond_emb.cond_keys = ["other"]
    with pytest.raises(ValueError, match="disagree"):
        adapter._scaled_targets(task, model, cfg)
