"""MatterGen configuration and condition checks; inference lives in external Python."""

import sys
from pathlib import Path

import yaml

from cryoxplorer.generation import deep_resources
from cryoxplorer.generation.parameters import DIFFUSION, validate_parameters


def normalize_config(data, path, runtime_options):
    validate_parameters({k: data[k] for k in DIFFUSION if k in data}, DIFFUSION)
    config = deep_resources.normalize(
        data,
        path,
        runtime_options,
        project="mattergen",
        commit="92423660a8bd70e83679086e88f88596d484dc16",
        defaults={"diffusion_guidance_factor": 2.0, **{key: rule["default"] for key, rule in DIFFUSION.items()}},
    )
    factor = config["diffusion_guidance_factor"]
    if type(factor) not in (int, float) or not 0 < factor <= sys.float_info.max:
        raise ValueError("diffusion_guidance_factor must be positive and finite")
    if Path(config["model_dir"]).name not in {"mattergen_base", "chemical_system"}:
        raise ValueError("MatterGen supports verified mattergen_base or chemical_system assets only")
    model = yaml.safe_load((Path(config["model_dir"]) / "config.yaml").read_text())
    for key in ("lightning_module", "diffusion_module", "model"):
        model = model.get(key) if isinstance(model, dict) else None
    if not isinstance(model, dict):
        raise ValueError(
            "Invalid mattergen model configuration: expected lightning_module.diffusion_module.model mapping"
        )
    fields = set(model.get("property_embeddings_adapt", {})) | set(model.get("property_embeddings", {}))
    expected = {"chemical_system"} if Path(config["model_dir"]).name == "chemical_system" else set()
    if fields != expected:
        raise ValueError("MatterGen checkpoint configuration does not match its declared mode")
    return config


def resource_files(config):
    return deep_resources.resource_files(config, "mattergen")


def normalize_conditions(mode, conditions, config):
    from pymatgen.core import Element

    if mode == "unconditional" and Path(config["model_dir"]).name == "mattergen_base" and not conditions:
        return {}
    if (
        mode != "chemical_system"
        or Path(config["model_dir"]).name != "chemical_system"
        or set(conditions) != {"elements"}
    ):
        raise ValueError("MatterGen mode, conditions and checkpoint do not agree")
    elements = conditions["elements"]
    if not isinstance(elements, list) or not elements or any(not isinstance(x, str) for x in elements):
        raise ValueError("elements must be a nonempty list")
    elements = [str(Element(x)) for x in elements]
    # Same allowed element domain used by the pinned upstream model.
    import ast

    source = Path(config["source_root"]) / "mattergen/common/utils/globals.py"
    tree = ast.parse(source.read_text())
    allowed = next(
        ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "SELECTED_ATOMIC_NUMBERS" for t in node.targets)
    )
    if len(set(elements)) != len(elements) or any(Element(x).Z not in allowed for x in elements):
        raise ValueError("Duplicate or unsupported chemical-system elements")
    return {"elements": sorted(elements)}


def validate_candidate(mode, conditions, info):
    if mode == "chemical_system" and set(info["composition"]) != set(conditions["elements"]):
        raise ValueError("Candidate element set disagrees with chemical_system")


def prepare(*args, **kwargs):
    raise ValueError("MatterGen requires task input and external runtime.python")
