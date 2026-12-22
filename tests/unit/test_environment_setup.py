"""Workbench diagnostics, registration and structured generation regression tests."""

from uuid import uuid4

import pytest

from cryoxplorer.agent.resources import Resources
from cryoxplorer.agent.service import Agent


def test_optional_tools_never_block_pyxtal(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "cryoxplorer.agent.resources.shutil.which", lambda name: "/bin/taskset" if name == "taskset" else None
    )
    agent = Agent(Resources(tmp_path / "workspace"))
    result = agent.handle("diagnostics", {"target": {"generator": "pyxtal", "operation": "generate"}})
    required = {row["key"] for row in result["checks"] if row["required"]}
    assert "pyxtal" in required
    assert not required.intersection({"ap", "buildcell", "mace-torch", "sbatch", "libcudart.so"})
    assert not agent.resources.workspace.exists()


def test_inline_pyxtal_no_yaml(tmp_path):
    pytest.importorskip("pyxtal")
    agent = Agent(Resources(tmp_path / "workspace"))
    data = {
        "id": uuid4().hex,
        "settings": {
            "name": "NaCl225",
            "formulas": ["NaCl"],
            "options": {"num_structures": 1},
            "generation": {
                "name": "pyxtal",
                "mode": "formula",
                "parameters": {"space_group": 225, "formula_units": 4, "seed": 1},
            },
        },
    }
    preview = agent.handle("validate", data)
    assert preview["generator"] == "pyxtal"
    assert not agent.resources.workspace.exists()
    data["settings"]["generation"]["parameters"]["runtime"] = {"python": "/bin/false"}
    with pytest.raises(ValueError):
        agent.handle("validate", data)


def test_method_catalog_scopes_controls_by_mode(tmp_path):
    response = Agent(Resources(tmp_path / "work")).handle("generators", {})
    assert isinstance(response, dict)
    catalog = response["generators"]
    assert isinstance(catalog, dict)
    assert sum(len(item["fields"]) for item in catalog.values()) == 9
    seed = catalog["airss"]["fields"]["formula"]
    assert seed["SYMMNO"]["multiple"] and seed["SYMMNO"]["max"] == 230
    assert seed["MINSEP"]["type"] == "range" and seed["MINSEP"]["exclusiveMin"] == 0
    for key in ("PACKING", "CONS", "ACONS", "AUTOSLACK", "BREAKAMP"):
        assert seed[key]["optional"] and seed[key]["default"] is None
        assert key not in catalog["airss"]["parameters"]
    assert catalog["pyxtal"]["fields"]["formula"]["symprec"]["default"] == 0.01
    assert catalog["tcsp"]["fields"]["formula"]["target_space_group"]["optional"] is True
    diffusion = catalog["mattergen"]["fields"]
    assert "diffusion_guidance_factor" not in diffusion["unconditional"]
    assert "diffusion_guidance_factor" in diffusion["chemical_system"]
    flow = catalog["crystalflow"]["fields"]
    assert flow["formula"]["anneal_coords"]["default"] is True
    assert flow["unconditional"]["anneal_coords"]["default"] is False
    assert "anneal_coords" not in catalog["crystalflow"]["parameters"]
    assert "runtime" not in flow["formula"]


def test_register_model_optimistic_lock_and_backend(tmp_path, monkeypatch):
    from cryoxplorer.agent.planning import request

    monkeypatch.setenv("HOME", str(tmp_path))
    site = Resources(tmp_path / "workspace")
    agent = Agent(site)
    path = tmp_path / "mace.model"
    path.write_bytes(b"one")
    entry = {"name": "my-model", "kind": "model", "mode": "ase", "paths": {"model": "~/mace.model"}}
    payload = {"entry": entry}
    first = agent.handle("registration_preview", payload)
    assert first["entry"]["paths"]["model"] == str(path)
    assert not site.workspace.exists()
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="fresh"):
        agent.handle("registration_save", {**payload, "confirmed": True, "preview": first["preview"]})
    fresh = agent.handle("registration_preview", payload)
    another = {"entry": {**entry, "name": "second"}}
    pending = agent.handle("registration_preview", another)
    agent.handle("registration_save", {**payload, "confirmed": True, "preview": fresh["preview"]})
    with pytest.raises(ValueError, match="fresh"):
        agent.handle("registration_save", {**another, "confirmed": True, "preview": pending["preview"]})
    with pytest.raises(ValueError, match="new short"):
        agent.handle("registration_preview", payload)
    assert not site.models
    agent = Agent(site)
    caps = agent.handle("check", {})
    assert caps["model_backends"] == {"my-model": "ase"}
    assert caps["models"]["my-model"]
    with pytest.raises(ValueError, match="different backend"):
        request(
            agent.resources,
            uuid4().hex,
            {"name": "trial", "formulas": ["Si"], "relaxation": {"backend": "symmetrix", "model": "my-model"}},
        )
    link = tmp_path / "linked.model"
    link.symlink_to(path)
    with pytest.raises(ValueError, match="symbolic"):
        agent.handle("registration_preview", {"entry": {**entry, "name": "sym", "paths": {"model": str(link)}}})
    with pytest.raises(ValueError, match="fields"):
        agent.handle("registration_preview", {"entry": {**entry, "name": "unsafe", "paths": {"python": "/bin/sh"}}})


def test_tcsp_register_and_detect_partial_dataset(tmp_path):
    from cryoxplorer.agent.planning import request
    from cryoxplorer.generation.tcsp.config import TCSP_PATHS
    from cryoxplorer.workflow.request import plan_run

    agent = Agent(Resources(tmp_path / "space"))
    root = tmp_path / "dataset"
    for key, name in TCSP_PATHS.items():
        if key.endswith("_dir"):
            (root / name).mkdir(parents=True)
        else:
            (root / name).parent.mkdir(exist_ok=True, parents=True)
            (root / name).write_bytes(b"data")
    payload = {"entry": {"name": "database", "kind": "tcsp", "mode": "formula", "paths": {"resource_root": str(root)}}}
    with pytest.raises(ValueError, match="vocab"):
        agent.handle("registration_preview", payload)
    (root / TCSP_PATHS["tokenizer_dir"] / "vocab.txt").write_text("Na")
    for filename in ("config.json", "model.safetensors"):
        (root / TCSP_PATHS["model_dir"] / filename).write_text("{}")
    first = agent.handle("registration_preview", payload)
    agent.handle("registration_save", {**payload, "confirmed": True, "preview": first["preview"]})
    target = {"generator": "tcsp", "profile": "database"}
    rows = agent.handle("diagnostics", {"target": target, "deep": True})["checks"]
    assert any(r["key"] == "SHA-256" and r["state"] == "ready" for r in rows)
    generation = {"name": "tcsp", "mode": "formula", "parameters": {"topn": 12, "save_metadata": True}}
    settings = {
        "name": "NaCl",
        "formulas": ["NaCl"],
        "profile": "database",
        "generation": generation,
        "options": {"num_structures": 2},
    }
    spec = plan_run(request(agent.resources, uuid4().hex, settings))[1]["spec"]
    assert spec["generator_config"]["topn"] == 12 and spec["num_structures"] == 2
    (root / TCSP_PATHS["database"]).unlink()
    rows = agent.handle("diagnostics", {"target": target})["checks"]
    assert any(r["key"] == "database" and r["state"] == "missing" and r["required"] for r in rows)


@pytest.mark.parametrize("structured", [False, True])
def test_gui_and_cli_task_snapshots_match_and_expire(tmp_path, structured):
    from dataclasses import replace

    import yaml

    from cryoxplorer.agent.planning import request
    from cryoxplorer.tasks import load_task_config
    from cryoxplorer.workflow.request import create_run, plan_run

    pytest.importorskip("pyxtal")
    task = {"task_id": "na1", "generation_mode": "formula", "conditions": {"formula": "NaCl"}}
    parameters = {"space_group": 225, "seed": 777, "max_count": 13, "formula_units": 4}
    if structured:
        from pathlib import Path

        example = Path(__file__).resolve().parents[2] / "examples/generators/pyxtal-rocksalt.yaml"
        parameters = yaml.safe_load(example.read_text())
    form = {"name": "pyxtal", "mode": "formula", "parameters": parameters, "tasks": [task]}
    settings = {"name": "crystal", "generation": form, "options": {"num_structures": 1}}
    run = request(Resources(tmp_path / "runs"), uuid4().hex, settings)
    destination, manifest, _ = plan_run(run)
    assert not destination.exists()
    with pytest.raises(ValueError, match="changed"):
        create_run(replace(run, generator_data={**parameters, "seed": 13}), expected_hash=manifest["config_hash"])
    root = create_run(run, expected_hash=manifest["config_hash"])
    snapshot = root / "inputs/tasks.yaml"
    assert yaml.safe_load((root / "inputs/generator.yaml").read_text()) == parameters
    from_file = load_task_config(snapshot)
    for key in ("tasks", "generator_config"):
        assert from_file[key] == manifest["spec"][key]
    cli = replace(run, generator="airss", task_config=snapshot, task_rows=None, generator_data=None)
    spec = plan_run(replace(cli, destination=tmp_path / "other"))[1]["spec"]
    assert spec["generator_assets"] == manifest["spec"]["generator_assets"]
    assert spec["tasks"] == manifest["spec"]["tasks"]
    assert spec["generator_config"] == manifest["spec"]["generator_config"]
    assert spec["num_structures"] == manifest["spec"]["num_structures"] == 1


@pytest.mark.parametrize("backend", ["ase", "symmetrix", "torch_sim"])
def test_replay_uses_only_requested_backend(tmp_path, backend):
    agent = Agent(Resources(tmp_path / "space"))
    result = agent.handle(
        "diagnostics", {"target": {"operation": "replay", "backend": backend, "generator": "mattergen"}}
    )
    rows = [r for r in result["checks"] if r["required"]]
    assert not any(r["group"] == "generators" for r in rows)
    assert {r["component"] for r in rows if r["group"] == "relaxation"} == {backend}
    assert any(r["key"] == "model" and r["state"] == "unregistered" for r in rows)


def test_gpu_availability_is_node_scoped_and_interpreters_are_not_started(tmp_path, monkeypatch):
    from cryoxplorer.agent.node import python_environments

    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path / ".conda/envs/generator/bin"
    root.mkdir(parents=True)
    exe = root / "python"
    marker = tmp_path / "unexpected"
    exe.write_text(f"#!/bin/sh\ntouch {marker}\n")
    exe.chmod(0o700)
    assert "~/.conda/envs/generator" in python_environments()
    agent = Agent(Resources(tmp_path / "space"))
    target = {"generator": "mattergen", "mode": "chemical_system", "slurm": True, "gres": "gpu:a100:1"}
    rows = agent.handle("diagnostics", {"target": target})["checks"]
    assert any(r["key"] == "nvidia-smi" and r["state"] == "unknown" and r["required"] for r in rows)
    assert any(r["key"] == "gres" and r["state"] == "ready" for r in rows)
    assert not marker.exists()


def test_task_only_limits_file_and_package_probes(tmp_path, monkeypatch):
    from cryoxplorer.agent import diagnostics

    def packages(name):
        assert name in {*diagnostics.BASE, "pyxtal"}
        return "1.1.5" if name == "pyxtal" else "7.0"

    monkeypatch.setattr(diagnostics, "_package", packages)
    monkeypatch.setattr(
        "cryoxplorer.agent.resources._cuda_runtime_visible", lambda: pytest.fail("No CUDA probe needed")
    )
    monkeypatch.setattr(diagnostics, "_profile_checks", lambda *args: pytest.fail("No external profile needed"))
    resource = Resources(
        tmp_path / "project", profiles={"broken": {"generator": "mattergen", "path": tmp_path / "missing.yaml"}}
    )
    rows = Agent(resource).handle("diagnostics", {"target": {"generator": "pyxtal"}, "task_only": True})["checks"]
    assert rows and all(r["required"] and r["component"] in {"core", "pyxtal"} for r in rows)


@pytest.mark.parametrize(
    "kind,mode",
    [
        ("mattergen", "chemical_system"),
        ("mattergen", "unconditional"),
        ("crystalflow", "formula"),
        ("crystalflow", "unconditional"),
    ],
)
def test_external_resource_registration_and_missing_weights(tmp_path, kind, mode, monkeypatch):
    from cryoxplorer.agent import diagnostics
    from cryoxplorer.agent.generators import structured

    env = tmp_path / "venv"
    (env / "bin").mkdir(parents=True)
    exe = env / "bin/python"
    exe.write_text("#!/bin/sh\nexit 99\n")
    exe.chmod(0o700)
    inventory = env / "inventory.json"
    inventory.write_text('{"versions":{"torch":"2.3.1"}}')
    src = tmp_path / "src"
    model = tmp_path / ("mattergen_base" if mode == "unconditional" else mode)
    model.mkdir()
    if kind == "mattergen":
        source = src / "mattergen/common/utils/globals.py"
        source.parent.mkdir(parents=True)
        source.write_text("SELECTED_ATOMIC_NUMBERS=[3,8]")
        (model / "config.yaml").write_text("lightning_module: {diffusion_module: {model: {}}}")
        weights = model / "checkpoints/last.ckpt"
        weights.parent.mkdir()
    else:
        (src / "diffcsp").mkdir(parents=True)
        for filename in ("hparams.yaml", "lattice_scaler.pt", "prop_scalers.pt", "prop_scaler.pt"):
            (model / filename).write_bytes(b"model")
        weights = model / "one.ckpt"
    weights.write_bytes(b"version https://git-lfs.github.com/spec/v1")
    agent = Agent(Resources(tmp_path / "project"))
    entry = {
        "name": "registered",
        "kind": kind,
        "mode": mode,
        "paths": {
            "environment": str(env),
            "environment_file": str(inventory),
            "source_root": str(src),
            "model_dir": str(model),
        },
    }
    with pytest.raises(ValueError, match="LFS"):
        agent.handle("registration_preview", {"entry": entry})
    weights.write_bytes(b"weights")
    monkeypatch.setattr(diagnostics, "_inspect_python", lambda *args: pytest.fail("Discovery cannot run Python"))
    token = agent.handle("registration_preview", {"entry": entry})["preview"]
    agent.handle("registration_save", {"entry": entry, "preview": token, "confirmed": True})
    info = agent.handle("generators", {})["profiles"][0]
    assert info["mode"] == mode and "python" not in info["runtime"]
    with pytest.raises(ValueError, match="matching registered"):
        structured(
            agent.resources,
            {
                "profile": "registered",
                "generation": {"name": kind, "mode": next(m for m in diagnostics.GENERATORS[kind].modes if m != mode)},
            },
        )
    weights.unlink()
    target = {"generator": kind, "mode": mode, "profile": "registered", "slurm": True, "gres": "gpu:1"}
    rows = agent.handle("diagnostics", {"target": target})["checks"]
    assert any(r["key"] == "checkpoint" and r["state"] == "missing" and r["required"] for r in rows)
    rows = agent.handle("diagnostics", {"target": {"generator": "pyxtal"}})["checks"]
    assert not any(r["component"] == kind and r["required"] for r in rows)


def test_expired_dependency_check_rejects_submit_before_launch(tmp_path, monkeypatch):
    from cryoxplorer.agent import diagnostics

    pytest.importorskip("pyxtal")
    agent = Agent(Resources(tmp_path / "workspace"))
    form = {"name": "pyxtal", "mode": "formula", "parameters": {"space_group": 225, "seed": 1}}
    payload = {
        "id": uuid4().hex,
        "settings": {"name": "trial", "formulas": ["NaCl"], "generation": form, "options": {"num_structures": 1}},
    }
    payload["preview"] = agent.handle("validate", payload)["preview"]
    original = diagnostics._package
    monkeypatch.setattr(diagnostics, "_package", lambda name: "77.1" if name == "pandas" else original(name))
    monkeypatch.setattr(agent, "_action", lambda *args: pytest.fail("Never launch a stale plan"))
    with pytest.raises(ValueError, match="Preview expired"):
        agent.handle("create", payload)


def test_registered_space_group_can_be_overridden_and_cleared(tmp_path):
    from cryoxplorer.agent.generators import structured

    registered = {"resource_root": str(tmp_path), "target_space_group": 221}
    resources = Resources(tmp_path / "work", profiles={"db": {"generator": "tcsp", "config": registered}})
    form = {"name": "tcsp", "mode": "formula", "parameters": {}}
    settings = {"profile": "db", "generation": form}
    assert structured(resources, settings)[1]["target_space_group"] == 221
    form["parameters"]["target_space_group"] = 225
    assert structured(resources, settings)[1]["target_space_group"] == 225
    form["parameters"]["target_space_group"] = None
    assert "target_space_group" not in structured(resources, settings)[1]
    assert registered["target_space_group"] == 221
    for key, value in [("topn", None), ("target_space_group", 0), ("target_space_group", 231), ("save_metadata", 1)]:
        form["parameters"] = {key: value}
        with pytest.raises(ValueError, match=key):
            structured(resources, settings)


@pytest.mark.parametrize(
    ("name", "mode", "key", "value"),
    [
        ("mattergen", "unconditional", "sampling_config_overrides", "x=3"),
        ("mattergen", "chemical_system", "position_snr", True),
        ("mattergen", "unconditional", "diffusion_guidance_factor", 1),
        ("crystalflow", "formula", "anneal_offset", 1.1),
        ("crystalflow", "unconditional", "anneal_lattice", "False"),
        ("pyxtal", "formula", "factor", float("inf")),
        ("pyxtal", "formula", "t_factor", 0),
        ("pyxtal", "formula", "angle_tolerance", 181),
    ],
)
def test_structured_scientific_controls_fail_before_resource_resolution(tmp_path, name, mode, key, value):
    from cryoxplorer.agent.generators import structured

    form = {"name": name, "mode": mode, "parameters": {key: value}}
    with pytest.raises(ValueError, match=key + "|Guidance"):
        structured(Resources(tmp_path / "work"), {"generation": form})


def test_historical_method_uses_frozen_single_mode_only():
    from cryoxplorer.agent.service import _generation_method

    frozen = {"generator": "mattergen", "tasks": {"a": {"generation_mode": "chemical_system"}}}
    assert _generation_method(frozen) == {"generation_mode": "chemical_system"}
    frozen["tasks"]["b"] = {"generation_mode": "unconditional"}
    assert _generation_method(frozen) == {}
    assert _generation_method({"generator": "mattergen"}) == {}
    old_csp = {"generator": "crystalflow", "generator_config": {"predict_types": False}}
    assert _generation_method(old_csp) == {"generation_mode": "formula"}


def test_hall_lookup_and_registered_alternatives(tmp_path):
    pytest.importorskip("pyxtal")
    from cryoxplorer.agent.generators import structured

    site = {"generator": "pyxtal", "config": {"factor": 1.3, "seed": 37, "space_group": 225, "hall_number": 523}}
    resources = Resources(tmp_path / "runs", profiles={"saved": site})
    agent = Agent(resources)
    info = agent.handle("pyxtal_symmetry", {"space_group": 166, "hall_number": 459})
    assert info["sites"][-1]["label"] == "1a"
    assert info["default_hall"] == 458 and info["hall_number"] == 459
    with pytest.raises(ValueError, match="does not belong"):
        agent.handle("pyxtal_symmetry", {"space_group": 166, "hall_number": 523})
    assert not resources.workspace.exists()
    lattice = dict(a=5.64, b=5.64, c=5.64, alpha=90, beta=90, gamma=90)
    form = {"name": "pyxtal", "mode": "formula", "parameters": {"lattice": lattice, "hall_number": None}}
    settings = {"generation": form, "profile": "saved"}
    _, cfg, _, _ = structured(resources, settings)
    assert cfg == {"space_group": 225, "seed": 37, "lattice": lattice}
    assert site["config"]["factor"] == 1.3 and "lattice" not in site["config"]
    form["parameters"] = {"lattice": None}
    assert structured(resources, settings)[1] == site["config"]
