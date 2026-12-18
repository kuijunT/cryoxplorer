"""Versioned task inputs and config loading; identity helpers live in cryoxplorer.identity."""

from pathlib import Path

from cryoxplorer.identity import TASK_SCHEMA, execution_ids, fixed_formula, generation_formula, identity_field

__all__ = [
    "TASK_SCHEMA",
    "execution_ids",
    "fixed_formula",
    "generation_formula",
    "identity_field",
    "load_task_config",
]


def load_task_config(filename):
    import yaml

    from cryoxplorer.config.generators import load_generator_config
    from cryoxplorer.records import digest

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
    return {
        "generator": generator,
        "generator_config": config,
        "tasks": normalize_tasks(generator, config, data.get("tasks")),
        "source": {"path": str(path), "sha256": digest(path)},
    }


def normalize_tasks(generator, config, rows):
    """Validate task identity and mode against the effective generator configuration."""
    from cryoxplorer.generation.registry import normalize_conditions
    from cryoxplorer.records import canonical, component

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
    return tasks
