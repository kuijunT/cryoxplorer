"""Static, lazy Adapter dispatch for seed/search and finite-candidate preparation."""

from dataclasses import dataclass
from importlib import import_module
from pathlib import Path


@dataclass(frozen=True)
class GeneratorSpec:
    kind: str
    adapter: str
    modes: tuple[str, ...] = ("formula",)
    external_adapter: str | None = None
    devices: tuple[str, ...] = ("cpu",)
    requires_external_python: bool = False

    def __post_init__(self):
        if not self.devices or set(self.devices) - {"cpu", "cuda"}:
            raise ValueError("Unsupported generation devices")
        if (
            not self.modes
            or len(set(self.modes)) != len(self.modes)
            or set(self.modes) - {"formula", "chemical_system", "unconditional", "property"}
        ):
            raise ValueError("Unsupported or duplicate generation modes")
        if self.kind not in {"seed", "candidates"}:
            raise ValueError(f"Unsupported Generator protocol: {self.kind}")


GENERATORS = {
    "airss": GeneratorSpec("seed", "cryoxplorer.generation.airss"),
    "tcsp": GeneratorSpec("candidates", "cryoxplorer.generation.tcsp.preparation"),
    "pyxtal": GeneratorSpec("candidates", "cryoxplorer.generation.pyxtal"),
    "mattergen": GeneratorSpec(
        "candidates",
        "cryoxplorer.generation.mattergen",
        ("unconditional", "chemical_system", "property"),
        "cryox_mattergen",
        ("cuda",),
        True,
    ),
    "crystalflow": GeneratorSpec(
        "candidates",
        "cryoxplorer.generation.crystalflow",
        ("formula", "unconditional", "property"),
        "cryox_crystalflow",
        ("cuda",),
        True,
    ),
}


def generator_kind(name):
    if name not in GENERATORS:
        raise ValueError(f"Unknown generator: {name}")
    return GENERATORS[name].kind


def generator_adapter(name):
    generator_kind(name)
    return import_module(GENERATORS[name].adapter)


def algorithm_config(config):
    return {k: v for k, v in config.items() if k != "runtime"} if "runtime" in config else config


def prepare_generator(name, formula, template, workdir, config=None, *, num_structures=None):
    result = generator_adapter(name).prepare(formula, template, workdir, algorithm_config(config or {}), num_structures)
    return _validate_preparation(name, result)


def _validate_preparation(name, result):
    kind = generator_kind(name)
    if not isinstance(result, dict) or result.get("kind") != kind:
        raise ValueError(f"Invalid {name} preparation: expected kind={kind}")
    if kind == "seed":
        valid = isinstance(result.get("seed"), Path)
    else:
        cells = result.get("cells")
        valid = isinstance(cells, list) and bool(cells) and all(isinstance(cell, Path) for cell in cells)
    if not valid:
        raise ValueError(f"Invalid {name} preparation: expected seed Path or nonempty cells list[Path]")
    return result


def hash_resource_files(paths):
    from cryoxplorer.records import digest

    return {str(path): digest(path) for path in paths}


def generator_assets(name, config):
    return hash_resource_files(generator_adapter(name).resource_files(algorithm_config(config)))


def normalize_conditions(name, mode, conditions, config):
    generator_kind(name)
    if mode not in GENERATORS[name].modes:
        raise ValueError(f"Generator {name} does not support mode {mode}")
    if not isinstance(conditions, dict):
        raise ValueError("conditions must be a mapping")
    adapter = generator_adapter(name)
    if hasattr(adapter, "normalize_conditions"):
        normalized = adapter.normalize_conditions(mode, conditions, algorithm_config(config))
        if not isinstance(normalized, dict):
            raise ValueError("Adapter normalized conditions must be a mapping")
        return normalized
    from cryoxplorer.datasets.schema import normalize_formula

    if mode != "formula" or set(conditions) != {"formula"}:
        raise ValueError("Formula mode requires only a formula condition")
    normalize_formula(conditions["formula"])
    return dict(conditions)


def prepare_task(request, template, workdir, config, *, num_structures=None):
    name = request["generator"]
    # Validate saved conditions with the same Adapter before executing its scientific code.
    normalized = normalize_conditions(name, request["generation_mode"], request["conditions"], config)
    if normalized != request["conditions"]:
        raise ValueError("Saved task conditions are not normalized")
    adapter = generator_adapter(name)
    if hasattr(adapter, "prepare_task"):
        result = adapter.prepare_task(request, template, workdir, algorithm_config(config), num_structures)
        return _validate_preparation(name, result)
    if request["generation_mode"] != "formula":
        raise ValueError(f"Generator {name} requires a prepare_task Adapter")
    return prepare_generator(
        name, request["conditions"]["formula"], template, workdir, config, num_structures=num_structures
    )
