"""Versioned run identity: formula runs versus generation-task runs."""

TASK_SCHEMA = 4
AUTOMATIC_SCHEMA = 5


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
