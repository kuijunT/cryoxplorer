"""Expose editable scientific parameters while keeping runtime policy on the computing host."""

import math
import re
from pathlib import Path

import yaml

from cryoxplorer.agent.model_discovery import validate_shared_paths
from cryoxplorer.agent.node import _entry
from cryoxplorer.agent.resources import Resources, check_files
from cryoxplorer.config.generators import DEFAULT_CONFIG_DIR
from cryoxplorer.generation.models import check_conditions, profile_model
from cryoxplorer.generation.parameters import TARGETS, method_fields, model_catalog, validate_parameters
from cryoxplorer.generation.registry import GENERATORS
from cryoxplorer.generation.tcsp.config import TCSP_PATHS, tcsp_resource_paths

# Older clients enumerate this exact set of example values. New clients use the
# per-mode fields below. Paths and runtime.env belong to trusted registrations.
PARAMETERS = {
    "airss": {},
    "pyxtal": {"space_group": 225, "formula_units": 4, "seed": 2718, "max_count": 10},
    "tcsp": {"topn": 10, "save_metadata": False},
    "mattergen": {"seed": 2718, "sampling_batch_size": 2, "diffusion_guidance_factor": 2.0},
    "crystalflow": {"seed": 2718, "sampling_batch_size": 2, "ode_steps": 100},
}
EXTERNAL = {"mattergen", "crystalflow"}


def trusted_python(python: str):
    """Preserve the chosen venv symlink and verify the executable before any probe."""
    path = Path(python)
    if not re.fullmatch(r"python(?:3(?:[.]\d+)?)?", path.name) or python != _entry(str(path.parent.parent), path.name):
        raise ValueError("Choose a trusted bin/python interpreter")
    with path.open("rb") as stream:
        if stream.read(4) != b"\x7fELF":
            raise ValueError("Use a Linux Python binary, not a wrapper script")


def _read(path):
    check_files(path)
    if path.stat().st_size > 4 * 1024**2:
        raise ValueError("Profile exceeds 4 MiB")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise ValueError("Invalid profile YAML") from error
    if not isinstance(data, dict):
        raise ValueError("Expected a profile mapping")
    return data


def _profile_source(profile):
    """Return the effective parameters and the YAML file used to resolve relative paths."""
    name = profile["generator"]
    if "config" in profile:
        return profile["config"].copy(), [], {}, None
    path = profile["path"]
    data = _read(path)
    tasks, options = [], {}
    if profile.get("kind") == "task":
        if data.get("generator") != name or data.get("version") != 1:
            raise ValueError("Invalid task profile or mismatched generator")
        tasks, options = data["tasks"], data.get("generator_options", {})
        if not isinstance(tasks, list) or not 1 <= len(tasks) <= 10000 or not isinstance(options, dict):
            raise ValueError("Invalid generation tasks or options")
        path = path.parent / data.get("generator_config", DEFAULT_CONFIG_DIR / f"{name}.yaml")
        data = _read(path)
    for key in ("resource_root", "source_root", "model_dir", "environment_file", "seed_cell"):
        if key in data and not (name == "tcsp" and key != "resource_root"):
            data[key] = str(path.parent / Path(data[key]).expanduser())
    runtime = data.get("runtime", {})
    if "python" in runtime:
        runtime["python"] = str(path.parent / Path(runtime["python"]).expanduser())
    return data, tasks, options, path


def profile_data(profile):
    """Read site YAML or a workbench registration, retaining original path resolution."""
    data, tasks, options, _ = _profile_source(profile)
    return data, tasks, options


def profile_resources(profile):
    """Include indirect generator YAML and TCSP files in source ownership checks."""
    data, _, options, path = _profile_source(profile)
    tcsp = tcsp_resource_paths(data) if profile["generator"] == "tcsp" else {}
    return profile, path, data, options, tcsp


def catalog(resources: Resources):
    """Return a non-executable subset of each profile for editing a copy."""
    profiles = []
    for key, profile in resources.profiles.items():
        if profile.get("alias_for"):
            continue
        name = profile["generator"]
        item = {"name": key, "generator": name, "kind": profile.get("kind", "formula")}
        try:
            data, tasks, options = profile_data(profile)
            mode = profile.get("mode") or (tasks[0]["generation_mode"] if tasks else "formula")
            model = profile_model(name, mode, data["model_dir"]) if name in EXTERNAL else None
            if model:
                item["model_id"] = model
            controls = method_fields(name, mode, model) if name != "airss" else {}
            fields = {k: v for k, v in (data | options).items() if k in controls and v is not None}
            validate_parameters(fields, controls)
            if name == "pyxtal":
                fields.setdefault("formula_units", 1)
            rows = []
            for row in tasks:
                conditions = row["conditions"]
                if (
                    not isinstance(conditions, dict)
                    or not isinstance(row["task_id"], str)
                    or row["generation_mode"] not in GENERATORS[name].modes
                ):
                    raise ValueError("Invalid generation task")
                if "formula" in conditions and not isinstance(conditions["formula"], str):
                    raise ValueError("Invalid formula")
                if "elements" in conditions and (
                    not isinstance(conditions["elements"], list)
                    or not all(isinstance(v, str) for v in conditions["elements"])
                ):
                    raise ValueError("Invalid elements")
                if model:
                    check_conditions(name, model, mode, conditions)
                    validate_parameters(
                        {k: v for k, v in conditions.items() if k not in {"formula", "elements"}}, TARGETS
                    )
                rows.append(
                    {
                        "task_id": row["task_id"],
                        "generation_mode": row["generation_mode"],
                        "conditions": {k: v for k, v in conditions.items() if k in TARGETS},
                    }
                )
            if any(r["generation_mode"] != mode for r in rows):
                raise ValueError("Choose a single mode per profile")
            runtime = data.get("runtime", {})
            if not isinstance(runtime, dict):
                raise ValueError("Invalid runtime")
            item.update(
                parameters=fields,
                tasks=rows,
                mode=mode,
                available=True,
                runtime={
                    k: runtime[k]
                    for k in ("device", "omp_threads", "mkl_threads", "timeout")
                    if (k == "device" and runtime.get(k) in ("cuda", "cpu"))
                    or (k != "device" and type(runtime.get(k)) in (int, float) and math.isfinite(runtime[k]))
                },
            )
            if name == "airss" and not tasks:
                seed = Path(data.get("seed_cell", "ref_seed.cell"))
                check_files(seed)
                if seed.stat().st_size <= 262144:
                    item["seed"] = seed.read_text()
        except (KeyError, ValueError, OSError, TypeError, AttributeError):
            item["available"] = False
        if "shared_name" in profile:
            item.update({k: profile[k] for k in ("shared_name", "aliases", "model_status", "reason")})
            item["available"] = item["available"] and profile["model_status"] == "ready"
        profiles.append(item)
    return {
        "profiles": profiles,
        "generators": {
            name: {
                "modes": spec.modes,
                "devices": spec.devices,
                "external": spec.requires_external_python,
                "parameters": PARAMETERS[name],
                "models": model_catalog(name),
                "fields": {mode: method_fields(name, mode) for mode in spec.modes},
            }
            for name, spec in GENERATORS.items()
        },
    }


def structured(resources, settings):
    """Resolve an allowlisted edit into raw adapter inputs for the shared planner."""
    form = settings["generation"]
    if not isinstance(form, dict) or set(form) - {"name", "mode", "parameters", "tasks", "model_id"}:
        raise ValueError("Invalid generator form")
    name = form.get("name")
    mode = form.get("mode")
    if name not in GENERATORS or name == "airss" or mode not in GENERATORS[name].modes:
        raise ValueError("Unsupported generator or generation mode")
    params = form.get("parameters", {})
    if not isinstance(params, dict):
        raise ValueError("Unknown scientific parameter")
    if "model_id" in form and name not in EXTERNAL:
        raise ValueError("model_id requires an external generator")
    rules = method_fields(name, mode)
    # An explicit null clears an optional registered value. Omission inherits it.
    cleared = {k for k, v in params.items() if v is None and rules.get(k, {}).get("optional")}
    params = {k: v for k, v in params.items() if k not in cleared}
    validate_parameters(params, rules)
    profile = settings.get("profile")
    data, options = {}, {}
    if profile:
        registered = resources.profiles.get(profile)
        if not registered or registered["generator"] != name or registered.get("mode", mode) != mode:
            raise ValueError("Choose a matching registered configuration")
        data, saved_tasks, options = profile_data(registered)
        if registered.get("shared_name") or registered.get("alias_for"):
            validate_shared_paths(data, name)
        if any(row.get("generation_mode") != mode for row in saved_tasks):
            raise ValueError("Registered task profile and selected mode do not match")
    elif name != "pyxtal":
        raise ValueError(f"Register resources for {name} first")
    if name == "tcsp" and not data.get("resource_root"):
        raise ValueError(f"TCSP needs a resource root for {', '.join(TCSP_PATHS)}")
    rows = form.get("tasks")
    if rows is not None:
        if (
            not isinstance(rows, list)
            or not 1 <= len(rows) <= 10000
            or any(not isinstance(row, dict) or row.get("generation_mode") != mode for row in rows)
        ):
            raise ValueError("Specify 1–10000 tasks in the chosen mode")
    elif mode != "formula" or name == "crystalflow":
        raise ValueError("This generation mode requires tasks")
    if name in EXTERNAL:
        model = profile_model(name, mode, data.get("model_dir", ""))
        if form.get("model_id", model) != model:
            raise ValueError("Selected model does not match the registered checkpoint")
        validate_parameters(params, method_fields(name, mode, model))
        if not isinstance(data.get("runtime"), dict) or not data["runtime"].get("python"):
            raise ValueError("Register a trusted Python environment")
        trusted_python(data["runtime"]["python"])
    for key in cleared:
        data.pop(key, None)
    if name == "pyxtal" and "lattice" in params:
        data.pop("factor", None)
    if name == "crystalflow":
        if "step_lr" in params:
            data.pop("ode_steps", None)
        if "ode_steps" in params:
            data.pop("step_lr", None)
    data.update(params)
    topn = data.pop("topn", options.get("topn")) if name == "tcsp" else None
    return name, data, rows, topn
