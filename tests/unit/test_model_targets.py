"""Verify the public model matrix, scaled targets, exclusivity, and trajectory publication."""

from pathlib import Path

import pytest
import yaml

from matcsg.agent.model_discovery import OFFICIAL_FOLDERS
from matcsg.generation import crystalflow, deep_resources, frozen, mattergen, registry
from matcsg.generation.models import CHECKPOINTS, MODEL_FILES, MODELS, profile_model, verify_model_files
from matcsg.generation.parameters import TARGETS, method_fields, model_catalog, validate_parameters

EXAMPLES = Path(__file__).resolve().parents[2] / "examples/generators"


@pytest.fixture
def model_files(tmp_path, monkeypatch):
    """Provide standalone native metadata and isolate git and runtime installation checks."""
    source = tmp_path / "src"
    globals_py = source / "mattergen/common/utils/globals.py"
    globals_py.parent.mkdir(parents=True)
    globals_py.write_text("SELECTED_ATOMIC_NUMBERS = [3, 8]\n")
    versions = tmp_path / "versions.json"
    versions.write_text('{"versions": {}}')

    def normalize(data, path, runtime_options, *, defaults, **kwargs):
        return {"sampling_batch_size": 2, **defaults, **data}

    monkeypatch.setattr(deep_resources, "normalize", normalize)

    def make(project, model):
        directory = tmp_path / model
        directory.mkdir(exist_ok=True)
        mode, keys = MODELS[project][model]
        payload: dict[str, dict[str, object]]
        if project == "mattergen":
            names = {"chemical_system" if key == "elements" else key: {} for key in keys}
            network = {"model": {"property_embeddings_adapt": names}}
            payload = {"lightning_module": {"diffusion_module": network}}
            (directory / "config.yaml").write_text(yaml.safe_dump(payload))
        else:
            payload = {"model": {"decoder": {"pred_type": "formula" not in keys}}}
            if mode == "property":
                payload["model"]["guide_threshold"] = 0.1
                key = keys[-1]
                payload["data"] = {"properties": ["unused", key], "conditions": [key]}
            (directory / "hparams.yaml").write_text(yaml.safe_dump(payload))
        return {"source_root": str(source), "model_dir": str(directory), "environment_file": str(versions)}

    return make


def test_release_manifest_and_control_matrix():
    names = set(MODELS["mattergen"]) | set(MODELS["crystalflow"])
    assert (len(MODELS["mattergen"]), len(MODELS["crystalflow"])) == (9, 4)
    assert names == set(CHECKPOINTS) == set(MODEL_FILES)
    for project in MODELS:
        for model, spec in model_catalog(project).items():
            assert spec["mode"] in registry.GENERATORS[project].modes
            assert profile_model(project, spec["mode"], "/models/" + model) == model
            keys = [target["key"] for target in spec["conditions"]]
            assert keys == list(MODELS[project][model][1])
            fields = spec["fields"]
            assert fields["record_trajectories"]["default"] is False
            if project == "crystalflow":
                assert ("guide_factor" in fields) == (spec["mode"] == "property")
                assert ("dataset" in fields) == ("anneal_type" in fields) == ("formula" not in keys)
            else:
                assert ("diffusion_guidance_factor" in fields) == bool(keys)
                assert "N" not in fields and "num_steps" not in fields


@pytest.mark.parametrize("project,model", [(p, m) for p, models in MODELS.items() for m in models])
def test_public_yaml_and_model_exclusivity(model_files, project, model):
    example = EXAMPLES / project / f"{model}-tasks.yaml"
    data = yaml.safe_load(example.read_text())
    assert data["version"] == 1 and data["generator"] == project
    path = example.parent / data["generator_config"]
    params = yaml.safe_load(path.read_text())
    assert params.pop("runtime")["device"] == "cuda"
    assert params["model_dir"] == f"~/packages/{project}/{OFFICIAL_FOLDERS[project]}/{model}"
    inputs = model_files(project, model)
    controls = {k: v for k, v in params.items() if k not in inputs}
    mode, keys = MODELS[project][model]
    fields = method_fields(project, mode, model)
    validate_parameters(controls, fields)
    normalize = registry.generator_adapter(project).normalize_config
    config = normalize(inputs | controls, path, {})
    assert config["model_id"] == model
    assert normalize(inputs, path, {}) == config
    for rule, field in fields.items():
        assert config.get(rule) == field["default"]
    for row in data["tasks"]:
        assert row["generation_mode"] == mode
        conditions = row["conditions"]
        assert set(conditions) == set(keys)
        assert registry.normalize_conditions(project, mode, conditions, config) == conditions
        for other_mode, other_keys in MODELS[project].values():
            if other_keys != keys:
                bad = {key: TARGETS[key]["example"] for key in other_keys}
                with pytest.raises(ValueError, match="requires"):
                    registry.normalize_conditions(project, other_mode, bad, config)
        with pytest.raises(ValueError, match="requires"):
            registry.normalize_conditions(project, mode, {**conditions, "other": 1}, config)

    root = Path(config["model_dir"])
    hashes = {str(root / name): value for name, value in MODEL_FILES[model].items()}
    weights = str(root / ("checkpoints/last.ckpt" if project == "mattergen" else "release.ckpt"))
    hashes[weights] = CHECKPOINTS[model]
    verify_model_files(config, hashes)
    for filename in hashes:
        with pytest.raises(ValueError, match="SHA-256"):
            verify_model_files(config, hashes | {filename: "0" * 64})


@pytest.mark.parametrize("key", [k for k in TARGETS if k not in {"elements", "formula"}])
def test_numeric_target_domain(key):
    example = TARGETS[key]["example"]
    validate_parameters({key: example}, TARGETS)
    invalid = [True, False, str(example), None, float("inf"), float("nan"), 10**350]
    if key == "space_group":
        invalid.extend([0, 1.5, 231])
    elif key == "ml_bulk_modulus":
        invalid.extend([0, -1])
    elif key not in {"pressure", "formation_energy_per_atom"}:
        invalid.append(-1)
    for value in invalid:
        with pytest.raises(ValueError, match=key):
            validate_parameters({key: value}, TARGETS)


def test_joint_targets_and_hard_composition(model_files):
    cfg = model_files("mattergen", "chemical_system_energy_above_hull")
    raw = {"energy_above_hull": 0.05, "elements": ["O", "Li"]}
    normalized = mattergen.normalize_conditions("property", raw, cfg)
    assert normalized == {**raw, "elements": ["Li", "O"]}
    assert raw["elements"] == ["O", "Li"]
    for bad in [[], "Li-O", ["Li", "Li"], ["Xe"], [1]]:
        with pytest.raises(ValueError, match="elements"):
            mattergen.normalize_conditions("property", {**raw, "elements": bad}, cfg)
    with pytest.raises(ValueError, match="element set"):
        mattergen.validate_candidate("property", normalized, {"composition": {"O": 1}})
    conditions = {"formula": "Si3O6", "pressure": 10}
    crystalflow.validate_candidate("property", conditions, {"composition": {"Si": 3, "O": 6}})
    with pytest.raises(ValueError, match="counts"):
        crystalflow.validate_candidate("property", conditions, {"composition": {"Si": 1, "O": 2}})


def test_flow_step_rounding_and_conditional_fields(model_files, tmp_path):
    cfg = model_files("crystalflow", "DNG-mp-20-Ef")

    def load(**kw):
        return crystalflow.normalize_config(cfg | kw, tmp_path / "config.yaml", {})

    for step, count in [(0.4, 2), (1 / 3.5, 4), (1, 1), (0.002, 500)]:
        result = load(step_lr=step)
        assert result["ode_steps"] == count and result["step_lr"] == step
    for prior in ["mp_20", "alex_20", "alex_mp_20", "perov_5"]:
        assert load(dataset=prior)["dataset"] == prior
    for bad in [
        {"step_lr": 0.05, "ode_steps": 20},
        {"step_lr": 1e-300},
        {"step_lr": 1.1},
        {"step_lr": 0},
        {"ode_steps": 2.5},
        {"dataset": "alex"},
        {"guide_factor": 0},
        {"anneal_type": True},
        {"anneal_type": True, "guide_factor": 1.00001},
        {"record_trajectories": 1},
    ]:
        with pytest.raises(ValueError):
            load(**bad)
    assert load(anneal_type=True, guide_factor=1.4)["anneal_type"]
    cfg = model_files("crystalflow", "CSP-mp-calypso-60")
    for bad in [{"anneal_type": False}, {"dataset": "mp_20"}]:
        with pytest.raises(ValueError, match="Unknown"):
            load(**bad)
    assert load(guide_factor=1.25)["guide_factor"] == 1.25
    cfg = model_files("crystalflow", "DNG-mp-20")
    with pytest.raises(ValueError, match="guide_factor"):
        load(guide_factor=1.0)


def test_mattergen_corrector_and_guidance_rules(model_files, tmp_path):
    cfg = model_files("mattergen", "mattergen_base")
    path = tmp_path / "config.yaml"
    for key in ("position_max_step_size", "cell_max_step_size", "cell_snr", "position_snr"):
        for value in (0, False, float("inf"), "2"):
            with pytest.raises(ValueError, match=key):
                mattergen.normalize_config({**cfg, key: value}, path, {})
    with pytest.raises(ValueError, match="diffusion_guidance_factor"):
        mattergen.normalize_config({**cfg, "diffusion_guidance_factor": 2}, path, {})
    assert mattergen.normalize_config({**cfg, "n_steps_corrector": 0}, path, {})["n_steps_corrector"] == 0
    cfg = model_files("mattergen", "dft_band_gap")
    (Path(cfg["model_dir"]) / "config.yaml").write_text("lightning_module: {diffusion_module: {model: {}}}")
    with pytest.raises(ValueError, match="declared mode"):
        mattergen.normalize_config(cfg, path, {})


@pytest.mark.parametrize("fault", ["missing", "symlink", "link", "dir", "empty", "collision", None])
def test_explicit_trajectory_publication(tmp_path, fault):
    cache = tmp_path / ".prepared"
    source = cache / "generation-trajectories"
    target = tmp_path / source.name
    source.mkdir(parents=True)
    path = source / "sample-000001.extxyz"
    other = tmp_path / "private"
    other.write_bytes(b"internal contents")
    if fault == "symlink":
        path.symlink_to(other)
    elif fault == "link":
        path.hardlink_to(other)
    elif fault == "dir":
        source.rmdir()
        source.symlink_to(tmp_path)
    elif fault != "missing":
        path.write_bytes(b"" if fault == "empty" else b"example")
    record = {"spec": {"generator_config": {"record_trajectories": False}, "num_structures": 1}}
    frozen._publish_trajectories(cache, record)
    assert not target.exists()
    record["spec"]["generator_config"]["record_trajectories"] = True
    if fault == "collision":
        target.mkdir()
        with pytest.raises(FileExistsError):
            frozen._publish_trajectories(cache, record)
    elif fault:
        with pytest.raises(ValueError):
            frozen._publish_trajectories(cache, record)
        assert not target.exists()
    else:
        frozen._publish_trajectories(cache, record)
        frozen._publish_trajectories(cache, record)
        assert not source.exists() and (target / path.name).read_bytes() == b"example"
    assert other.read_bytes() == b"internal contents"
