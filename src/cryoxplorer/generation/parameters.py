"""Mode-specific scientific controls shared by the workbench and generator adapters."""

import sys
from typing import Any

from cryoxplorer.generation.models import MODELS


def _integer(default, minimum=1, maximum=None):
    return {"type": "integer", "default": default, "min": minimum, **({"max": maximum} if maximum else {})}


def _positive(default):
    return {"type": "number", "default": default, "exclusiveMin": 0}


def _toggle(default):
    return {"type": "boolean", "default": default}


_SEED = _integer(2718, 0, 2**32 - 1)
_SAMPLING = {"seed": _SEED, "sampling_batch_size": _integer(2), "record_trajectories": _toggle(False)}
DIFFUSION = {
    "n_steps_corrector": _integer(1, 0),
    "position_snr": _positive(0.4),
    "cell_snr": _positive(0.2),
    "position_max_step_size": _positive(1e6),
    "cell_max_step_size": _positive(1e6),
}
TARGETS = {
    "elements": {"type": "elements", "example": ["Li", "O"]},
    "formula": {"type": "formula", "example": "Si3O6"},
    "space_group": {"type": "integer", "min": 1, "max": 230, "example": 225},
    "dft_band_gap": {"type": "number", "unit": "eV", "min": 0, "example": 2.0},
    "dft_mag_density": {"type": "number", "unit": "μB/Å³", "min": 0, "example": 0.15},
    "ml_bulk_modulus": {"type": "number", "unit": "GPa", "exclusiveMin": 0, "example": 200.0},
    "energy_above_hull": {"type": "number", "unit": "eV/atom", "min": 0, "example": 0.05},
    "hhi_score": {"type": "number", "min": 0, "example": 1000.0},
    "pressure": {"type": "number", "unit": "GPa", "example": 10.0},
    "formation_energy_per_atom": {"type": "number", "unit": "eV/atom", "example": -2.0},
}
_FLOW_STEPS = {
    "ode_steps": _integer(100),
    "step_lr": {**_positive(None), "max": 1.0, "optional": True},
}
_FLOW_TYPES = {
    "anneal_type": _toggle(False),
    "dataset": {"type": "choice", "default": "mp_20", "choices": ["mp_20", "alex_20", "alex_mp_20", "perov_5"]},
}
CRYSTAL = {
    "space_group": _integer(225, 1, 230),
    "formula_units": _integer(4),
    "seed": _SEED,
    "max_count": _integer(10),
    "factor": _positive(1.1),
    "t_factor": _positive(1.0),
    "symprec": _positive(0.01),  # Å
    "angle_tolerance": {**_positive(5.0), "max": 180},  # degrees
    "hall_number": {**_integer(None, 1, 530), "optional": True},
    "conventional": _toggle(True),
    "use_asu": _toggle(False),
    "lattice": {"type": "lattice", "default": None, "optional": True},
    "sites": {"type": "sites", "default": None, "optional": True},
    "element_pairs": {"type": "distances", "default": None, "optional": True},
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
    "SYMMOPS": {"type": "range", "min": 1, "max": 48},
    "MINSEP": {"type": "range", "exclusiveMin": 0},
    "VARVOL": _positive(None),
    "PACKING": {"type": "number", "exclusiveMin": 0, "max": 1},
    "SLACK": {"type": "number", "min": 0, "exclusiveMax": 1},
    "AUTOSLACK": {"type": "number", "min": 0, "exclusiveMax": 1},
    "CONS": {"type": "number", "min": 0, "max": 1},
    "ACONS": {"type": "number", "min": 0, "exclusiveMax": 1},
    "COMPACT": _toggle(False),
    "SYSTEM": {"type": "choice", "choices": ["Tric", "Mono", "Orth", "Tetra", "Rhom", "Hexa", "Cubi"]},
    "SYMMNO": {"type": "range", "min": 1, "max": 230, "multiple": True},
    "BREAKAMP": {"type": "number", "min": 0},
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


def method_fields(name: str, mode: str, model: str | None = None) -> dict[str, dict[str, Any]]:
    """Return only controls available in this mode, excluding runtime and resource paths."""
    if name == "airss":
        return {key: {"default": None, "optional": True, **value} for key, value in _SEED_FIELDS.items()}
    if name == "pyxtal":
        return CRYSTAL
    if name == "tcsp":
        return PROTOTYPE
    if name == "mattergen":
        guidance = {"diffusion_guidance_factor": _positive(2.0)} if mode != "unconditional" else {}
        return {**_SAMPLING, **guidance, **DIFFUSION}
    if name == "crystalflow":
        predict_types = mode == "unconditional" or (mode == "property" and model != "CSP-mp-calypso-60")
        guidance = {"guide_factor": _positive(1.0)} if mode == "property" else {}
        return {
            **_SAMPLING,
            **_FLOW_STEPS,
            **flow_controls(predict_types),
            **(_FLOW_TYPES if predict_types else {}),
            **guidance,
        }
    return {}


def model_catalog(name: str) -> dict:
    """Provide ordered targets and model-specific controls without exposing resource paths."""
    return {
        model: {
            "mode": mode,
            "conditions": [{"key": key, **TARGETS[key]} for key in keys],
            "fields": method_fields(name, mode, model),
        }
        for model, (mode, keys) in MODELS.get(name, {}).items()
    }


def validate_parameters(values: dict, fields: dict[str, dict[str, Any]]) -> None:
    """Check overrides without coercing booleans, strings or fractional counts."""
    for key, value in values.items():
        if key not in fields:
            raise ValueError(f"Unknown scientific parameter: {key}")
        rule = fields[key]
        if rule["type"] in {"lattice", "sites", "distances"}:
            from cryoxplorer.generation.crystal_controls import validate_control

            validate_control(key, value)
            continue
        if rule["type"] == "choice":
            if value not in rule["choices"]:
                raise ValueError(f"{key} must be one of {rule['choices']}")
            continue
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
