import json

import pytest
import yaml

from cryoxplorer.generation import registry
from cryoxplorer.tasks import execution_ids, identity_field, load_task_config


def write_task(tmp_path, **overrides):
    data = {
        "version": 1,
        "generator": "airss",
        "tasks": [{"task_id": "task-001", "generation_mode": "formula", "conditions": {"formula": "Si"}}],
    }
    data.update(overrides)
    path = tmp_path / "tasks.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


def test_formula_task_identity_and_old_spec(tmp_path):
    data = load_task_config(write_task(tmp_path))
    assert execution_ids(data) == ["task-001"]
    assert data["tasks"]["task-001"]["conditions"] == {"formula": "Si"}
    assert identity_field(data) == "task_id"
    assert execution_ids({"formulas": ["Si"]}) == ["Si"]
    assert identity_field({"formulas": ["Si"]}) == "formula"
    json.dumps(data)


@pytest.mark.parametrize("mode", ["chemical_system", "unconditional", "property", "unknown"])
def test_airss_modes_are_not_fabricated(mode):
    with pytest.raises(ValueError, match="does not support"):
        registry.normalize_conditions("airss", mode, {}, {})


@pytest.mark.parametrize("change", ["duplicate", "reserved", "unsafe", "extra", "empty", "chemical-as-formula"])
def test_invalid_tasks_do_not_create_run(tmp_path, change):
    row = {"task_id": "task-a", "generation_mode": "formula", "conditions": {"formula": "Si"}}
    rows = [row]
    if change == "duplicate":
        rows.append(dict(row))
    if change == "reserved":
        row["task_id"] = "inputs"
    if change == "unsafe":
        row["task_id"] = "../outside"
    if change == "extra":
        row["ignored"] = True
    if change == "empty":
        rows = []
    if change == "chemical-as-formula":
        row["conditions"] = {"chemical_system": "Li-O"}
    with pytest.raises(ValueError):
        load_task_config(write_task(tmp_path, tasks=rows))
    assert not (tmp_path / "runs").exists()


def test_task_generator_options_are_not_silently_ignored(tmp_path):
    with pytest.raises(ValueError, match="topn"):
        load_task_config(write_task(tmp_path, generator_options={"topn": 2}))


def test_invalid_task_yaml_is_reported(tmp_path):
    path = tmp_path / "invalid.yaml"
    path.write_text("{")
    with pytest.raises(ValueError, match="Invalid task YAML"):
        load_task_config(path)
