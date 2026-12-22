"""Opt-in, one-GPU CLI checks for all pinned model checkpoints and public YAML examples."""

import json
import math
import os
from pathlib import Path

import pytest
import yaml

from cryoxplorer import cli, records
from cryoxplorer.candidates import candidate_info, check_conditions
from cryoxplorer.generation.models import MODELS

EXAMPLES = Path(__file__).resolve().parents[2] / "examples/generators"
MODELS_ROOT = os.environ.get("CRYOX_TEST_MODELS")
pytestmark = pytest.mark.skipif(not MODELS_ROOT, reason="Set CRYOX_TEST_MODELS inside a GPU allocation")


def _task(directory, project, model, controls=None):
    """Use the documented defaults unless an isolated deployment is specified."""
    examples = EXAMPLES / project
    task = yaml.safe_load((examples / f"{model}-tasks.yaml").read_text())
    file = task["generator_config"]
    config = yaml.safe_load((examples / file).read_text())
    root = Path(os.environ["CRYOX_TEST_MODELS"]).expanduser()
    # Accept the shared packages root, a single generator root, or the older release layout.
    candidates = [root / project / "model" / model, root / model]
    if project == "crystalflow":
        candidates.append(root / "ckpt-v1.0.0" / model)
    config["model_dir"] = str(next((path for path in candidates if path.is_dir()), candidates[0]))
    if env_root := os.environ.get("CRYOX_TEST_ENVS"):
        env = Path(env_root) / project
        config["runtime"]["python"] = str(env / "bin/python")
        config["environment_file"] = str(env / "inventory.json")
    if source := os.environ.get("CRYOX_TEST_SOURCES"):
        config["source_root"] = str(Path(source) / project)
    if controls:
        if "step_lr" in controls:
            config.pop("ode_steps")
        config.update(controls)
    (directory / file).write_text(yaml.safe_dump(config))
    path = directory / "tasks.yaml"
    path.write_text(yaml.safe_dump(task))
    return path


CASES = [
    (
        name,
        model,
        2 if "elements" in keys or (name == "crystalflow" and keys) else 1,
        {"record_trajectories": model == "CSP-mp-calypso-60"},
    )
    for name, models in MODELS.items()
    for model, (_, keys) in models.items()
]
CASES.extend(
    [
        pytest.param(
            "mattergen",
            "mattergen_base",
            3,
            {"n_steps_corrector": 0, "record_trajectories": True},
            id="remainder-mattergen",
        ),
        pytest.param(
            "crystalflow",
            "DNG-mp-20",
            3,
            {
                "step_lr": 0.01,
                "dataset": "perov_5",
                "anneal_type": True,
                "anneal_slope": 1.0,
                "record_trajectories": True,
            },
            id="remainder-crystalflow",
        ),
        pytest.param(
            "mattergen",
            "dft_band_gap",
            1,
            {
                "seed": 1234,
                "sampling_batch_size": 1,
                "n_steps_corrector": 2,
                "position_snr": 0.33,
                "cell_snr": 0.11,
                "position_max_step_size": 500.0,
                "cell_max_step_size": 900.5,
                "diffusion_guidance_factor": 1.8,
                "record_trajectories": True,
            },
            id="custom-mattergen",
        ),
        pytest.param(
            "crystalflow",
            "DNG-mp-20-Ef",
            1,
            {
                "seed": 1234,
                "sampling_batch_size": 1,
                "step_lr": 0.02,
                "dataset": "alex_20",
                "anneal_coords": True,
                "anneal_lattice": True,
                "anneal_type": True,
                "anneal_slope": 1.2,
                "anneal_offset": 0.25,
                "guide_factor": 1.3,
                "record_trajectories": True,
            },
            id="custom-crystalflow",
        ),
    ]
)


def _check_diffusion_log(task, config, count):
    """Validate the final Hydra sampler and loader settings printed by pinned MatterGen."""
    parts = (task / "generation.log").read_text().split("\nsampler_partial:\n")[1:]
    batch = config["sampling_batch_size"]
    full, rest = divmod(count, batch)
    expected = [(batch, full * batch)] if full else []
    if rest:
        expected.append((rest, rest))
    for text, (size, samples) in zip(parts, expected, strict=True):
        settings = yaml.safe_load("sampler_partial:\n" + text.partition("\n\n")[0])
        loader = settings["condition_loader_partial"]
        assert (loader["batch_size"], loader["num_samples"]) == (size, samples)
        sampler = settings["sampler_partial"]
        assert sampler["N"] == 1000
        assert sampler["guidance_scale"] == config.get("diffusion_guidance_factor", 0)
        assert sampler["n_steps_corrector"] == config["n_steps_corrector"]
        for key, section in [("position", "pos"), ("cell", "cell")]:
            values = sampler["corrector_partials"][section]
            for option in ["snr", "max_step_size"]:
                assert values[option] == config[f"{key}_{option}"]


def _check_observed(frozen, project, conditions):
    """Independently check native inputs, including the release pressure and energy scalers."""
    values = {k: v for k, v in conditions.items() if k != "formula"}
    if not values:
        return
    if "elements" in values:
        values["chemical_system"] = "-".join(values.pop("elements"))
    observed = json.loads((frozen / "observed-targets.json").read_text())
    assert set(observed) == set(values)
    for key, raw in values.items():
        data = observed[key]
        if key == "chemical_system":
            assert raw in data["raw"] and raw in data["scaled"]
            continue
        if project == "crystalflow":
            mean, std = {
                "pressure": (109.36430358886719, 138.14833068847656),
                "formation_energy_per_atom": (-1.2262845039367676, 1.0109670162200928),
            }[key]
        else:
            assert data["raw"] and all(x == pytest.approx(raw) for x in data["raw"])
            mean, std = data.get("mean", 0), data.get("std", 1)
            if data.get("log10"):
                raw = math.log10(raw)
        assert data["scaled"] and all(x == pytest.approx((raw - mean) / std, abs=1e-5) for x in data["scaled"])


@pytest.mark.parametrize("project,model,count,controls", CASES)
def test_native_generation(tmp_path, project, model, count, controls):
    """Check actual CELL data, strict composition checks, trajectory and frozen resume."""
    from ase.io import iread

    record = controls["record_trajectories"]
    path = _task(tmp_path, project, model, controls)
    root = tmp_path / "run"
    args = [
        "run",
        "--task-config",
        str(path),
        "--num-structures",
        str(count),
        "--workers",
        "1",
        "--omp-threads",
        "2",
        "--no-progress",
        "--candidate-timeout",
        "1200",
        "--run-dir",
        str(root),
        "--output-dir",
        str(tmp_path / "out"),
    ]
    assert cli.main(args) == 0
    task = root / "sample"
    spec = records.read_run(root)["spec"]
    assert spec["generator_config"]["model_id"] == model
    assert controls.items() <= spec["generator_config"].items()
    if project == "mattergen":
        _check_diffusion_log(task, spec["generator_config"], count)
    request = spec["tasks"]["sample"]
    assert request["conditions"] == yaml.safe_load(path.read_text())["tasks"][0]["conditions"]
    frozen = task / ".prepared"
    if os.environ.get("CRYOX_OBSERVE_TARGETS") == "1":
        _check_observed(frozen, project, request["conditions"])
    state = json.loads((frozen / "prepared.json").read_text())
    assert state["generated_count"] == count
    rows = records.candidate_records(task)
    assert len(rows) == len(state["entries"])
    assert len(rows) + len(state.get("candidate_errors", [])) == count
    assert any(row["status"] == "GENERATED" for row in rows)
    for item in state["entries"]:
        info = candidate_info(frozen / item["path"])
        if not item["input_error"]:
            check_conditions(info, spec, "sample")
            assert info == item["input_info"]
            if model == "DNG-mp-20" and count == 3:
                assert info["atom_count"] == 5
    paths = sorted((task / "generation-trajectories").glob("*.extxyz"))
    assert len(paths) == (count if record else 0)
    for trajectory in paths:
        n_frames = sum(1 for _ in iread(trajectory, format="extxyz"))
        if project == "crystalflow":
            assert n_frames == spec["generator_config"]["ode_steps"] + 1
        else:
            assert n_frames == 1000 * (1 + spec["generator_config"]["n_steps_corrector"])
    print(
        model,
        [r["status"] for r in rows],
        [e["input_error"] or e["input_info"]["composition"] for e in state["entries"]],
    )
    before = (task / "generation.log").read_bytes()
    assert cli.main(["status", str(root), "--json"]) == 0
    assert cli.main(["resume", str(root), "--no-progress"]) == 0
    assert (task / "generation.log").read_bytes() == before
    assert json.loads((frozen / "prepared.json").read_text()) == state


@pytest.mark.parametrize("project,model,count,controls", CASES)
def test_cli_and_workbench_equivalence(tmp_path, project, model, count, controls):
    """Compare effective configurations, normalized targets and resource identities before sampling."""
    from dataclasses import replace
    from uuid import uuid4

    from cryoxplorer.agent.generators import catalog
    from cryoxplorer.agent.planning import request
    from cryoxplorer.agent.resources import Resources
    from cryoxplorer.workflow.request import plan_run

    path = _task(tmp_path, project, model, controls)
    profiles = {"official": {"generator": project, "kind": "task", "path": path}}
    resources = Resources(tmp_path / "work", profiles=profiles)
    choices = catalog(resources)
    profile = choices["profiles"][0]
    assert profile["available"] and profile["model_id"] == model
    rules = choices["generators"][project]["models"][model]["fields"]
    params = {k: v["default"] for k, v in rules.items()} | profile["parameters"]
    if params.get("step_lr") is not None:
        params.pop("ode_steps")
    form = {
        "name": project,
        "mode": profile["mode"],
        "model_id": model,
        "tasks": profile["tasks"],
        "parameters": params,
    }
    settings = {"name": model, "profile": "official", "generation": form, "options": {"num_structures": count}}
    run = request(resources, uuid4().hex, settings)
    gui = plan_run(run)[1]["spec"]
    command = replace(run, generator="airss", task_config=path, task_rows=None, generator_data=None)
    cli_spec = plan_run(replace(command, destination=tmp_path / "command"))[1]["spec"]
    for key in ("generator", "tasks", "generator_config", "generator_assets", "num_structures"):
        assert gui[key] == cli_spec[key], key
    assert gui["num_structures"] == count


def test_register_and_resolve_official_profiles(tmp_path):
    """Exercise real inventory files and directories through preview, locked save and selection."""
    from cryoxplorer.agent.generators import structured
    from cryoxplorer.agent.resources import Resources
    from cryoxplorer.agent.service import Agent

    agent = Agent(Resources(tmp_path / "workspace"))
    for project, models in MODELS.items():
        for model, (mode, _) in models.items():
            directory = tmp_path / model
            directory.mkdir()
            path = _task(directory, project, model)
            task = yaml.safe_load(path.read_text())
            params = yaml.safe_load((directory / task["generator_config"]).read_text())
            paths = {key: params[key] for key in ("model_dir", "source_root", "environment_file")}
            paths["environment"] = str(Path(params["runtime"]["python"]).expanduser().parent.parent)
            entry = {"name": model, "kind": project, "mode": mode, "paths": paths}
            preview = agent.handle("registration_preview", {"entry": entry})
            assert "checkpoint" in preview["checked"]
            assert (
                agent.handle("registration_save", {"entry": entry, "confirmed": True, "preview": preview["preview"]})[
                    "name"
                ]
                == model
            )

    info = agent.handle("generators", {})
    assert len(info["profiles"]) == 13
    for profile in info["profiles"]:
        model = profile["name"]
        assert profile["available"] and profile["model_id"] == model
        project, mode = profile["generator"], profile["mode"]
        fields = info["generators"][project]["models"][model]["fields"]
        controls = {k: v["default"] for k, v in fields.items()}
        form = {
            "name": project,
            "mode": mode,
            "parameters": controls,
            "model_id": model,
            "tasks": yaml.safe_load((tmp_path / model / "tasks.yaml").read_text())["tasks"],
        }
        name, data, rows, _ = structured(agent.resources, {"generation": form, "profile": model})
        assert name == project and Path(data["model_dir"]).name == model
        assert data["seed"] == 2718 and rows == form["tasks"]
        with pytest.raises(ValueError, match="does not match"):
            structured(agent.resources, {"generation": {**form, "model_id": "wrong"}, "profile": model})
