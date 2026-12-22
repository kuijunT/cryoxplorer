"""MatterGen configuration and condition checks; inference lives in external Python."""

import ast
from functools import lru_cache
from pathlib import Path

import yaml

from cryoxplorer.generation import deep_resources
from cryoxplorer.generation.models import MODELS, check_conditions
from cryoxplorer.generation.parameters import TARGETS, method_fields, validate_parameters


def normalize_config(data, path, runtime_options):
    """Validate the sampling controls and the actual condition embeddings at the pinned revision."""
    rules = method_fields("mattergen", "property")
    validate_parameters({k: data[k] for k in rules if k in data}, rules)
    config = deep_resources.normalize(
        data,
        path,
        runtime_options,
        project="mattergen",
        commit="92423660a8bd70e83679086e88f88596d484dc16",
        defaults={key: rule["default"] for key, rule in rules.items()},
    )
    model_name = Path(config["model_dir"]).name
    if model_name not in MODELS["mattergen"]:
        raise ValueError(f"Unsupported MatterGen model_dir, expected one of {list(MODELS['mattergen'])}")
    mode, keys = MODELS["mattergen"][model_name]
    if mode == "unconditional":
        if "diffusion_guidance_factor" in data:
            raise ValueError("diffusion_guidance_factor requires a conditioned model")
        config.pop("diffusion_guidance_factor", None)
    config["model_id"] = model_name
    model = yaml.safe_load((Path(config["model_dir"]) / "config.yaml").read_text())
    for key in ("lightning_module", "diffusion_module", "model"):
        model = model.get(key) if isinstance(model, dict) else None
    if not isinstance(model, dict):
        raise ValueError(
            "Invalid mattergen model configuration: expected lightning_module.diffusion_module.model mapping"
        )
    embeddings = [model.get(k, {}) for k in ("property_embeddings_adapt", "property_embeddings")]
    if not all(isinstance(mapping, dict) for mapping in embeddings):
        raise ValueError("Invalid MatterGen property embeddings")
    fields = set(embeddings[0]) | set(embeddings[1])
    expected = {"chemical_system" if key == "elements" else key for key in keys}
    if fields != expected:
        raise ValueError("MatterGen checkpoint configuration does not match its declared mode")
    return config


def resource_files(config):
    return deep_resources.resource_files(config, "mattergen")


@lru_cache(maxsize=4)
def _allowed_numbers(source: str):
    """Read the pinned element domain without importing the model on the login host."""
    tree = ast.parse(source)
    return next(
        ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "SELECTED_ATOMIC_NUMBERS" for t in node.targets)
    )


def normalize_conditions(mode, conditions, config):
    """Accept only complete target sets supported by the selected checkpoint."""
    from pymatgen.core import Element

    model = Path(config["model_dir"]).name
    check_conditions("mattergen", model, mode, conditions)
    targets = {k: v for k, v in conditions.items() if k != "elements"}
    validate_parameters(targets, TARGETS)
    if "elements" not in conditions:
        return targets
    elements = conditions["elements"]
    if not isinstance(elements, list) or not elements or any(not isinstance(x, str) for x in elements):
        raise ValueError("elements must be a nonempty list")
    elements = [str(Element(x)) for x in elements]
    source = Path(config["source_root"]) / "mattergen/common/utils/globals.py"
    allowed = _allowed_numbers(source.read_text())
    if len(set(elements)) != len(elements) or any(Element(x).Z not in allowed for x in elements):
        raise ValueError("Duplicate or unsupported chemical-system elements")
    return {"elements": sorted(elements), **targets}


def validate_candidate(mode, conditions, info):
    if "elements" in conditions and set(info["composition"]) != set(conditions["elements"]):
        raise ValueError("Candidate element set disagrees with chemical_system")


def prepare(*args, **kwargs):
    raise ValueError("MatterGen requires task input and external runtime.python")
