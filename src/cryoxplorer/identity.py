"""Versioned run identity: formula runs versus generation-task runs."""

TASK_SCHEMA = 4
AUTOMATIC_SCHEMA = 5
GROUPED_TASK_SCHEMA = 6
TASK_SCHEMAS = (TASK_SCHEMA, GROUPED_TASK_SCHEMA)


def execution_ids(spec):
    return list(spec["tasks"]) if "tasks" in spec else spec["formulas"]


def identity_field(spec):
    return "task_id" if "tasks" in spec else "formula"


def fixed_formula(spec, key):
    if "tasks" not in spec:
        return key
    request = spec["tasks"][key]
    if request["generation_mode"] == "formula" or (
        request.get("generator") == "crystalflow" and "pressure" in request["conditions"]
    ):
        return request["conditions"]["formula"]
    return None


def generation_formula(spec, key):
    return fixed_formula(spec, key) if "tasks" in spec else spec.get("generation_formulas", {}).get(key, key)
