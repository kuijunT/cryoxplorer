"""Mode-specific scientific controls shared by the workbench and generator adapters."""

import sys
from typing import Any


def _integer(default, minimum=1, maximum=None):
    return {"type": "integer", "default": default, "min": minimum, **({"max": maximum} if maximum else {})}


def _positive(default):
    return {"type": "number", "default": default, "exclusiveMin": 0}


def _toggle(default):
    return {"type": "boolean", "default": default}


_SEED = _integer(2718, 0, 2**32 - 1)
_SAMPLING = {"seed": _SEED, "sampling_batch_size": _integer(2)}
DIFFUSION = {"n_steps_corrector": _integer(1, 0), "position_snr": _positive(0.4), "cell_snr": _positive(0.2)}
CRYSTAL = {
    "space_group": _integer(225, 1, 230),
    "formula_units": _integer(4),
    "seed": _SEED,
    "max_count": _integer(10),
    "factor": _positive(1.1),
    "t_factor": _positive(1.0),
    "symprec": _positive(0.01),  # Å
    "angle_tolerance": {**_positive(5.0), "max": 180},  # degrees
}
PROTOTYPE = {
    "topn": _integer(10),
    "save_metadata": _toggle(False),
    "allow_oxidation_fallback": _toggle(True),
    "target_space_group": {**_integer(None, 1, 230), "optional": True},
}
# Seed values come from the registered .cell, never from synthetic UI defaults.
_SEED_FIELDS = {
    "NFORM": {"type": "range", "min": 1},
    "SYMMOPS": {"type": "range", "min": 1},
    "SYMMNO": _integer(None, 1, 230),
    "SYSTEM": {"type": "choice", "choices": ["Tric", "Mono", "Orth", "Tetra", "Rhom", "Hexa", "Cubi"]},
    "SLACK": {"type": "number", "min": 0},
    "COMPACT": _toggle(False),
    "VARVOL": _positive(None),
    "MINSEP": _positive(None),
    "element_pairs": {"type": "pairs"},
}


def flow_controls(predict_types: bool) -> dict[str, dict[str, Any]]:
    """Preserve CSP coordinate annealing and the unconditioned sampler's original defaults."""
    return {
        "anneal_coords": _toggle(not predict_types),
        "anneal_lattice": _toggle(False),
        "anneal_slope": {"type": "number", "default": 0.0 if predict_types else 5.0, "min": 0},
        "anneal_offset": {"type": "number", "default": 0.0, "min": 0, "max": 1},
    }


def method_fields(name: str, mode: str) -> dict[str, dict[str, Any]]:
    """Return only controls available in this mode, excluding runtime and resource paths."""
    if name == "airss":
        return {key: {"default": None, "optional": True, **value} for key, value in _SEED_FIELDS.items()}
    if name == "pyxtal":
        return CRYSTAL
    if name == "tcsp":
        return PROTOTYPE
    if name == "mattergen":
        guidance = {"diffusion_guidance_factor": _positive(2.0)} if mode == "chemical_system" else {}
        return {**_SAMPLING, **guidance, **DIFFUSION}
    if name == "crystalflow":
        return {**_SAMPLING, "ode_steps": _integer(100), **flow_controls(mode == "unconditional")}
    return {}


def validate_parameters(values: dict, fields: dict[str, dict[str, Any]]) -> None:
    """Check scalar overrides without coercing booleans, strings or fractional counts."""
    for key, value in values.items():
        if key not in fields:
            raise ValueError(f"Unknown scientific parameter: {key}")
        rule = fields[key]
        if rule["type"] == "boolean":
            if type(value) is not bool:
                raise ValueError(f"{key} must be a boolean")
            continue
        if rule["type"] == "integer" and type(value) is not int:
            raise ValueError(f"{key} must be an integer")
        if type(value) not in (int, float) or not abs(value) <= sys.float_info.max:
            raise ValueError(f"{key} must be a finite number")
        if "min" in rule and value < rule["min"]:
            raise ValueError(f"{key} must be at least {rule['min']}")
        if "max" in rule and value > rule["max"]:
            raise ValueError(f"{key} must be at most {rule['max']}")
        if "exclusiveMin" in rule and value <= rule["exclusiveMin"]:
            raise ValueError(f"{key} must be positive")
