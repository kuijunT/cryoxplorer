"""CrystalFlow local assets, native guidance and exact crystal-cell count constraints."""

import math
from pathlib import Path

import yaml

from cryoxplorer.generation import deep_resources
from cryoxplorer.generation.models import MODELS, check_conditions
from cryoxplorer.generation.parameters import TARGETS, method_fields, validate_parameters
from cryoxplorer.generation.pyxtal import _counts


def _model_id(hp: dict) -> str:
    """Infer conditioning from the decoder and guidance path, not the dataset labels alone."""
    model = hp.get("model") if isinstance(hp, dict) else None
    if not isinstance(model, dict):
        raise ValueError("Invalid crystalflow model configuration: expected model.decoder mapping")
    decoder = model.get("decoder")
    if not isinstance(decoder, dict) or type(decoder.get("pred_type", False)) is not bool:
        raise ValueError("Invalid crystalflow model configuration: expected model.decoder mapping")
    predict = decoder.get("pred_type", False)
    if model.get("guide_threshold") is None:
        return "DNG-mp-20" if predict else "CSP-mp-20"
    key = "formation_energy_per_atom" if predict else "pressure"
    data = hp.get("data")
    if (
        not isinstance(data, dict)
        or data.get("conditions") != [key]
        or not isinstance(data.get("properties"), list)
        or key not in data["properties"]
    ):
        raise ValueError(f"CrystalFlow checkpoint must condition on {key} and supply a matching scaler")
    return "DNG-mp-20-Ef" if predict else "CSP-mp-calypso-60"


def normalize_config(data, path, runtime_options):
    """Resolve the effective integration count using the pinned sampler's round(1 / step_lr)."""
    controls = method_fields("crystalflow", "property")
    overrides = {key: data[key] for key in controls if key in data}
    validate_parameters(overrides, controls)
    steps = data.get("ode_steps", 100)
    if "step_lr" in data:
        if "ode_steps" in data:
            raise ValueError("Select either ode_steps or step_lr")
        inverse = 1 / data["step_lr"]
        if not math.isfinite(inverse) or inverse > 2**53 - 1:
            raise ValueError("step_lr is too small to represent the integration count")
        steps = round(inverse)
    config = deep_resources.normalize(
        data,
        path,
        runtime_options,
        project="crystalflow",
        commit="9c25ff0245d787efd87c9d1d797a8968443608cc",
        defaults={"seed": controls["seed"]["default"], "ode_steps": steps, **overrides},
    )
    directory = Path(config["model_dir"])
    model = _model_id(yaml.safe_load((directory / "hparams.yaml").read_text()))
    if directory.name in MODELS["crystalflow"] and directory.name != model:
        raise ValueError("CrystalFlow checkpoint configuration does not match its directory")
    mode, keys = MODELS["crystalflow"][model]
    rules = method_fields("crystalflow", mode, model)
    validate_parameters(overrides, rules)
    config.update(model_id=model, predict_types="formula" not in keys)
    for key, field in rules.items():
        if not field.get("optional"):
            config.setdefault(key, field["default"])
    # In the pinned sampler type annealing only affects the unguided branch.
    if config.get("anneal_type") and abs(config.get("guide_factor", 0) - 1) < 1e-4:
        raise ValueError("anneal_type has no effect with guide_factor ≈ 1")
    return config


def resource_files(config):
    return deep_resources.resource_files(config, "crystalflow")


def normalize_conditions(mode, conditions, config):
    """Keep full atom counts for CSP, including pressure-guided requests."""
    model = config.get("model_id") or ("DNG-mp-20" if config["predict_types"] else "CSP-mp-20")
    check_conditions("crystalflow", model, mode, conditions)
    targets = {k: v for k, v in conditions.items() if k != "formula"}
    validate_parameters(targets, TARGETS)
    if "formula" in conditions:
        _counts(conditions["formula"], 1)
        targets["formula"] = conditions["formula"].strip()
    return targets


def validate_candidate(mode, conditions, info):
    if "formula" in conditions and info["composition"] != _counts(conditions["formula"], 1):
        raise ValueError("Candidate does not preserve full crystal-cell counts")


def prepare(*args, **kwargs):
    raise ValueError("CrystalFlow inference requires external runtime.python")
