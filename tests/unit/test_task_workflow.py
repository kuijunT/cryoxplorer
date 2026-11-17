import json
import os
from pathlib import Path

import pytest
import yaml

from cryoxplorer import records, workflow
from cryoxplorer.generation import registry
from cryoxplorer.relaxation.config import RelaxationConfig


@pytest.mark.parametrize("generate_only", [True, False])
def test_mixed_compositions_share_existing_loop(task_setup, fake_ap, generate_only):
    create, calls, resource, task_file = task_setup
    root = create(generate_only=generate_only, compositions=["Li2O", "LiO", "Li4O2", "Si", "broken"])
    manifest = records.read_run(root)
    assert manifest["schema_version"] == 4 and "formulas" not in manifest["spec"]
    result = workflow.run_task(root, "sample-001")
    assert (result["status"], result["attempted"], result["failed"]) == ("DONE", 5, 2)
    assert (result["produced_count"], result["valid_candidate_count"], result["committed_count"]) == (5, 3, 5)
    rows = records.candidate_records(root / "sample-001")
    assert [row["status"] for row in rows] == [("GENERATED" if generate_only else "CONVERGED")] * 3 + ["INVALID"] * 2
    assert [row["composition"] for row in rows[:3]] == [{"Li": 2, "O": 1}, {"Li": 1, "O": 1}, {"Li": 4, "O": 2}]
    assert all(row["task_id"] == "sample-001" and row["generator"] == "p2-fake" for row in rows)
    assert all("Fake" not in row.get("composition", {}) for row in rows)
    assert all(row["schema_version"] == 4 for row in rows)
    assert all(records.artifact_path(root / "sample-001", row["input_path"]).is_relative_to(
        Path(manifest["spec"]["output_dir"]) / "tasks/sample-001") for row in rows)
    before = {p: p.read_bytes() for p in (root / "sample-001/records").glob("a*.json")}
    task_file.unlink()
    assert workflow.run_task(root, "sample-001")["status"] == "DONE"
    assert calls.read_text().splitlines() == ["sample-001"]
    assert all(p.read_bytes() == data for p, data in before.items())
    if generate_only:
        assert not fake_ap[1].exists()
    else:
        assert [n for line in fake_ap[1].read_text().splitlines() for n in json.loads(line)["attempts"]] == [1, 2, 3]


@pytest.mark.parametrize("mode,conditions", [("unconditional", {}), ("property", {"max_atoms": 3}),
                                              ("formula", {"formula": "Li2O"})])
def test_supported_modes(task_setup, mode, conditions):
    create, calls, _, _ = task_setup
    root = create(mode=mode, conditions=conditions)
    result = workflow.run_task(root, "sample-001")
    assert result["status"] == "DONE" and result["attempted"] > 0
    assert calls.read_text().splitlines() == ["sample-001"]


def test_property_and_conflicting_conditions_rejected(task_setup):
    create, _, _, _ = task_setup
    with pytest.raises(ValueError, match="conditions"):
        create(mode="property", conditions={"band_gap": 2})
    with pytest.raises(ValueError, match="conditions"):
        create(mode="unconditional", conditions={"formula": "Si"})
