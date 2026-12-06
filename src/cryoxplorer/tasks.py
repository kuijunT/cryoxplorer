"""Versioned task inputs and identity lookup; no execution loop or state machine."""

from pathlib import Path

TASK_SCHEMA = 4


def execution_ids(spec):
    return list(spec["tasks"]) if "tasks" in spec else spec["formulas"]


def identity_field(spec):
    return "task_id" if "tasks" in spec else "formula"


def fixed_formula(spec, key):
    if "tasks" not in spec:
        return key
    request = spec["tasks"][key]
    return request["conditions"]["formula"] if request["generation_mode"] == "formula" else None


def generation_formula(spec, key):
    return fixed_formula(spec, key) if "tasks" in spec else spec.get("generation_formulas", {}).get(key, key)


def load_task_config(filename):
    import yaml

    from cryoxplorer.config.generators import load_generator_config
    from cryoxplorer.generation.registry import normalize_conditions
    from cryoxplorer.records import canonical, component, digest

    path = Path(filename).expanduser().resolve()
    try:
        data = yaml.safe_load(path.read_text())
    except (yaml.YAMLError, UnicodeError) as error:
        raise ValueError(f"Invalid task YAML {path}: {error}") from error
    if (
        not isinstance(data, dict)
        or type(data.get("version")) is not int
        or data.get("version") != 1
        or set(data) - {"version", "generator", "generator_config", "generator_options", "tasks"}
    ):
        raise ValueError("Task config requires version: 1, generator, optional generator_config, and tasks")
    generator = data.get("generator")
    if not isinstance(generator, str):
        raise ValueError("Task config requires a generator name")
    config_file = data.get("generator_config")
    if config_file is not None and (not isinstance(config_file, str) or not config_file):
        raise ValueError("generator_config must be a path")
    options = data.get("generator_options", {})
    if not isinstance(options, dict) or any(not isinstance(key, str) for key in options):
        raise ValueError("generator_options must be a mapping with string keys")
    config = load_generator_config(
        generator, path.parent / config_file if config_file is not None else None, runtime_options=options
    )
    rows = data.get("tasks")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Task config tasks must be a nonempty list")
    tasks = {}
    reserved = {"inputs", "submissions", "run.json", "local-execution.json", "worker.sbatch"}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"task_id", "generation_mode", "conditions"}:
            raise ValueError("Each task requires exactly task_id, generation_mode, conditions")
        key = component(row["task_id"])
        if key in reserved or len(key) > 128 or key in tasks:
            raise ValueError(f"Reserved or duplicate task_id: {key}")
        mode = row["generation_mode"]
        conditions = normalize_conditions(generator, mode, row["conditions"], config)
        tasks[key] = {"task_id": key, "generator": generator, "generation_mode": mode, "conditions": conditions}
    canonical(tasks)  # Reject non-JSON conditions and NaN before any directory is created.
    return {
        "generator": generator,
        "generator_config": config,
        "tasks": tasks,
        "source": {"path": str(path), "sha256": digest(path)},
    }
