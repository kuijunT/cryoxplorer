"""CrystalFlow local assets and exact crystal-cell count constraints."""

from pathlib import Path

import yaml

from cryoxplorer.generation import deep_resources
from cryoxplorer.generation.pyxtal import _counts


def normalize_config(data, path, runtime_options):
    config = deep_resources.normalize(
        data,
        path,
        runtime_options,
        project="crystalflow",
        commit="9c25ff0245d787efd87c9d1d797a8968443608cc",
        defaults={"ode_steps": 100},
    )
    hp = yaml.safe_load((Path(config["model_dir"]) / "hparams.yaml").read_text())
    model = hp.get("model") if isinstance(hp, dict) else None
    decoder = model.get("decoder") if isinstance(model, dict) else None
    if not isinstance(decoder, dict):
        raise ValueError("Invalid crystalflow model configuration: expected model.decoder mapping")
    config["predict_types"] = bool(decoder.get("pred_type", False))
    return config


def resource_files(config):
    return deep_resources.resource_files(config, "crystalflow")


def normalize_conditions(mode, conditions, config):
    if mode == "unconditional" and config["predict_types"] and not conditions:
        return {}
    if mode != "formula" or config["predict_types"] or set(conditions) != {"formula"}:
        raise ValueError("CrystalFlow mode, conditions and checkpoint do not agree")
    _counts(conditions["formula"], 1)
    return {"formula": conditions["formula"].strip()}


def validate_candidate(mode, conditions, info):
    if mode == "formula" and info["composition"] != _counts(conditions["formula"], 1):
        raise ValueError("Candidate does not preserve full crystal-cell counts")


def prepare(*args, **kwargs):
    raise ValueError("CrystalFlow inference requires external runtime.python")
