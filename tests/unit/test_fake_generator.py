"""P1 registration-only integration using real preparation children and fake AP."""

import json
import os
from pathlib import Path

import pytest

from cryoxplorer import records, workflow
from cryoxplorer.config.generators import load_generator_config
from cryoxplorer.generation import registry
from cryoxplorer.relaxation.config import RelaxationConfig


@pytest.fixture
def fake_generator(tmp_path, monkeypatch):
    adapters = Path(__file__).resolve().parents[1] / "fixtures/generators"
    monkeypatch.syspath_prepend(str(adapters))
    monkeypatch.setitem(registry.GENERATORS, "p1-fake", registry.GeneratorSpec("candidates", "p1_fake_adapter"))
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "sitecustomize.py").write_text(
        "from cryoxplorer.generation.registry import GENERATORS, GeneratorSpec\n"
        "GENERATORS['p1-fake'] = GeneratorSpec('candidates', 'p1_fake_adapter')\n"
    )
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(hooks), str(adapters), os.environ.get("PYTHONPATH", "")]))
    calls = tmp_path / "generator-calls.jsonl"
    monkeypatch.setenv("P1_FAKE_CALLS", str(calls))
    monkeypatch.setenv("FAKE_PARSE_CELL", "1")
    resource = tmp_path / "resource"
    resource.write_text("test resource")
    config = tmp_path / "fake.yaml"
    config.write_text("resource_file: resource\ncandidate_count: 3\n")
    return config, calls, resource


@pytest.mark.parametrize("generate_only", [True, False])
def test_registration_only_freeze_commit_and_resume(tmp_path, fake_generator, fake_ap, monkeypatch, generate_only):
    config, calls, resource = fake_generator
    root = workflow.prepare_run(
        tmp_path / "run",
        RelaxationConfig("ase", "ase:fake"),
        workflow.RunOptions(num_structures=3, chunk_size=2, candidate_timeout=20),
        formulas=["Na1Cl1"],
        generator="p1-fake",
        generator_config=config,
        generate_only=generate_only,
        ap_executable=str(fake_ap[0]),
        output_dir=tmp_path / "output",
    )
    before = records.read_run(root)
    assert "topn" not in before["spec"]["generator_config"]
    assert before["spec"]["generator_assets"] == {str(resource): records.digest(resource)}
    assert before["spec"]["generation_formulas"] == {"NaCl": "Na1Cl1"}
    original = records.commit_candidate

    def interrupt_after_first(*args, **kwargs):
        result = original(*args, **kwargs)
        if args[1] == 1:
            raise RuntimeError("P1 fault after durable first commit")
        return result

    monkeypatch.setattr(workflow.ingest, "commit_candidate", interrupt_after_first)
    assert workflow.run_formula(root, "NaCl")["status"] == "FAILED"
    directory = root / "NaCl"
    assert (directory / ".prepared/prepared.json").is_file()
    (first,) = records.candidate_records(directory)
    assert first["status"] == ("GENERATED" if generate_only else "CONVERGED")
    frozen_bytes = (directory / ".prepared/prepared.json").read_bytes()
    first_bytes = (directory / "records/a00000001.json").read_bytes()
    assert len(calls.read_text().splitlines()) == 1
    config.unlink()  # Resume must use the saved effective configuration, not the YAML.
    monkeypatch.setattr(workflow.ingest, "commit_candidate", original)
    result = workflow.run_formula(root, "NaCl")
    assert (result["status"], result["attempted"]) == ("DONE", 3)
    rows = records.candidate_records(directory)
    assert [row["attempt"] for row in rows] == [1, 2, 3]
    from ase.io import read
    from pymatgen.io.ase import AseAtomsAdaptor

    for row in rows:
        cell = records.artifact_path(directory, row["input_path"])
        atoms = read(cell, format="castep-cell", calculator_args={"keyword_tolerance": 3})
        assert AseAtomsAdaptor.get_structure(atoms).composition.as_dict() == {"Na": 1, "Cl": 1}
        if generate_only:
            assert "composition" not in row  # Existing GENERATED schema stores input identity, not parsed RES.
        else:
            assert row["composition"] == {"Na": 1, "Cl": 1}
    assert len({row["candidate_id"] for row in rows}) == 3
    assert all(
        row["input_sha256"] == records.digest(records.artifact_path(directory, row["input_path"])) for row in rows
    )
    assert all("metadata" not in row for row in rows)
    assert (directory / ".prepared/prepared.json").read_bytes() == frozen_bytes
    assert (directory / "records/a00000001.json").read_bytes() == first_bytes
    assert records.read_run(root) == before
    workflow.run_formula(root, "NaCl")
    assert len(calls.read_text().splitlines()) == 1
    if generate_only:
        assert not fake_ap[1].exists()
    else:
        ap_calls = [json.loads(line) for line in fake_ap[1].read_text().splitlines()]
        assert all(call["operation"] == "relax" for call in ap_calls)
        assert sum(call["attempts"].count(1) for call in ap_calls) == 1
    assert not list((tmp_path / "output").rglob("generation-orig"))


def test_fake_configuration_and_hash_failure(tmp_path, fake_generator, monkeypatch):
    config, calls, resource = fake_generator
    with pytest.raises(ValueError, match="topn"):
        load_generator_config("p1-fake", config, runtime_options={"topn": 1})
    settings = load_generator_config("p1-fake", config)
    resource.unlink()
    with pytest.raises(FileNotFoundError):
        load_generator_config("p1-fake", config)
    assert not calls.exists() and "topn" not in settings


def test_candidate_preparation_resource_change_is_rejected(tmp_path, fake_generator):
    config, calls, resource = fake_generator
    root = workflow.prepare_run(
        tmp_path / "run",
        RelaxationConfig("ase", "ase:fake"),
        formulas=["Si"],
        generator="p1-fake",
        generator_config=config,
        generate_only=True,
        output_dir=tmp_path / "output",
    )
    resource.write_text("changed after task creation")
    result = workflow.run_formula(root, "Si")
    assert result["status"] == "FAILED"
    assert "resource changed" in result["reason"]
    assert not (root / "Si/.prepared").exists()
    assert not calls.exists() and not records.candidate_records(root / "Si")
