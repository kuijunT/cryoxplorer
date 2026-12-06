"""Disposable TCSP data and stub oxidation inference, using the real preparation child and Mock AP."""

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest
import yaml
from pymatgen.core import Composition, Lattice, Structure
from pymatgen.io.cif import CifWriter

from cryoxplorer import cli
from cryoxplorer.config import generators
from cryoxplorer.generation.registry import prepare_generator
from cryoxplorer.records import (
    artifact_path,
    cached_progress,
    candidate_records,
    canonical,
    progress,
    read_run,
    write_json,
)
from cryoxplorer.relaxation.config import RelaxationConfig
from cryoxplorer.workflow import RunOptions, prepare_run, run_formula


@pytest.fixture
def tcsp_setup(tmp_path, monkeypatch, fake_ap):
    resources = tmp_path / "resources"
    for relative in ("data/mixed_data4", "BERTOS/trained_models/ICSD_CN", "BERTOS/tokenizer"):
        (resources / relative).mkdir(parents=True)
    (resources / "BERTOS/trained_models/ICSD_CN/weights").write_text("fake model")
    (resources / "BERTOS/tokenizer/vocab.txt").write_text("fake tokenizer")
    (resources / "data/data.csv").write_text(
        "material_id,full_formula,source_database\nself,Sr1Ti1O3,test\n"
        + "".join(f"b{i},Ba1Ti1O3,test\n" for i in range(8))
    )
    (resources / "data/matscholar-embedding.json").write_text(json.dumps({"Sr": [0], "Ba": [1], "Ti": [0], "O": [0]}))
    coords = [[0, 0, 0], [0.5, 0.5, 0.5], [0.5, 0, 0], [0, 0.5, 0], [0, 0, 0.5]]
    for i in range(8):
        structure = Structure(Lattice.cubic(4 + i * 0.01), ["Ba", "Ti", "O", "O", "O"], coords)
        CifWriter(structure).write_file(resources / f"data/mixed_data4/b{i}.cif")
    config = tmp_path / "tcsp.yaml"
    config.write_text(yaml.safe_dump({"resource_root": str(resources)}))
    monkeypatch.setattr(generators, "DEFAULT_CONFIG_DIR", tmp_path)
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "sitecustomize.py").write_text("""import json, os, time
from pathlib import Path
from pymatgen.core import Composition
from cryoxplorer.generation.tcsp.bertos import BertosPredictor
from cryoxplorer.generation.tcsp.core import TCSPGenerator
formula_states = json.loads(os.environ.get("PREP_FORMULA_STATES", "{}"))
BertosPredictor.__call__ = lambda self, formula: (formula_states[formula] if formula in formula_states else
    {s: {"Sr": 2, "Ba": 2, "Ti": 4, "O": -2}[s] for s in Composition(formula).as_dict()})
original = TCSPGenerator.generate
def generate(self, formula, **kwargs):
    with Path(os.environ["PREP_CALLS"]).open("a") as handle:
        handle.write(json.dumps({"formula": formula, "topn": kwargs["topn"]}) + "\\n")
    mode = os.environ.get("PREP_MODE", "good")
    if mode == "slow": time.sleep(60)
    if mode == "fail": raise ValueError("deliberate generation failure")
    result = original(self, formula, **kwargs)
    if mode == "empty": result["candidates"] = []
    return result
TCSPGenerator.generate = generate
""")
    calls = tmp_path / "preparation.jsonl"
    monkeypatch.setenv("PREP_CALLS", str(calls))
    monkeypatch.setenv("PYTHONPATH", str(hooks) + os.pathsep + os.environ.get("PYTHONPATH", ""))
    monkeypatch.setenv("FAKE_PARSE_CELL", "1")

    def create(
        *,
        target=None,
        attempts=20,
        chunk=3,
        metadata=False,
        generate_only=False,
        timeout=20,
        formula="Sr1Ti1O3",
        topn=1,
        ap_executable=None,
        **kwargs,
    ):
        config.write_text(yaml.safe_dump({"resource_root": str(resources), "save_metadata": metadata}))
        index = len(list(tmp_path.glob("run-*")))
        root = prepare_run(
            tmp_path / f"run-{index}",
            RelaxationConfig("ase", "ase:fake"),
            RunOptions(attempts, chunk, timeout, kwargs.pop("budget", None)),
            formulas=[formula],
            generator="tcsp",
            generator_config=config,
            ap_executable=ap_executable or str(fake_ap[0]),
            output_dir=tmp_path / f"output-{index}",
            generate_only=generate_only,
            topn=topn,
            **kwargs,
        )
        if target is not None:
            record = read_run(root)
            spec = record["spec"]
            spec["target_successes"] = target
            spec["max_attempts"] = spec.pop("num_structures")
            spec["time_budget_seconds"] = spec.pop("max_running_time")
            record["config_hash"] = hashlib.sha256(canonical(spec).encode()).hexdigest()
            write_json(root / "run.json", record)
        return root

    return create, calls, config, resources


def test_registry_seed_and_candidates_are_lazy(tmp_path):
    result = prepare_generator("airss", "Si", b"#VARVOL=20\n", tmp_path)
    assert result["kind"] == "seed" and result["seed"].read_text().startswith("#FORMULA=Si\n")
    code = """import sys
from cryoxplorer.cli import _workflow_args
args = _workflow_args('run', ['--formula', 'Si'])
assert args.generator == 'airss'
assert not any(m in sys.modules for m in ('torch', 'transformers', 'cryoxplorer.generation.tcsp'))
"""
    subprocess.run([sys.executable, "-B", "-c", code], check=True)


@pytest.mark.parametrize("metadata", [False, True])
def test_finite_candidates_frozen_once_metadata_ignored(tcsp_setup, fake_ap, metadata):
    create, calls, config, _ = tcsp_setup
    root = create(metadata=metadata)
    result = run_formula(root, "SrTiO3")
    assert (result["status"], result["reason"], result["attempted"], result["converged"]) == (
        "DONE",
        "inputs_exhausted",
        8,
        8,
    )
    assert json.loads(calls.read_text()) == {"formula": "Sr1Ti1O3", "topn": 1}
    record = read_run(root)
    assert record["spec"]["generation_formulas"] == {"SrTiO3": "Sr1Ti1O3"}
    frozen = root / "SrTiO3/.prepared"
    assert len(list((frozen / "candidates").glob("*.cell"))) == 8
    assert len(list((frozen / "candidates").glob("*.json"))) == (8 if metadata else 0)
    rows = candidate_records(root / "SrTiO3")
    assert [r["candidate_id"] + ".cell" for r in rows] == [
        Path(entry["path"]).name for entry in json.loads((frozen / "prepared.json").read_text())["entries"]
    ]
    assert all(
        re.fullmatch(rf"SrTiO3-\d{{6}}-\d{{6}}-{i:04d}-[0-9a-f]{{6}}", r["candidate_id"]) for i, r in enumerate(rows, 1)
    )
    assert len({r["preparation_hash"] for r in rows}) == 1
    assert all(r["composition"] == {"Sr": 1, "Ti": 1, "O": 3} for r in rows)
    assert [len(json.loads(line)["attempts"]) for line in fake_ap[1].read_text().splitlines()] == [3, 3, 2]
    original_calls = fake_ap[1].read_bytes()
    config.unlink()  # resume uses the frozen effective config, never the external YAML
    for sidecar in (frozen / "candidates").glob("*.json"):
        sidecar.write_text("deliberately invalid optional JSON")
    assert run_formula(root, "SrTiO3")["status"] == "DONE"
    assert fake_ap[1].read_bytes() == original_calls and len(calls.read_text().splitlines()) == 1


def test_chunk_and_metadata_do_not_change_scientific_inputs(tcsp_setup):
    create, _, _, _ = tcsp_setup
    roots = [create(chunk=1), create(chunk=4, metadata=True)]
    for root in roots:
        assert run_formula(root, "SrTiO3")["attempted"] == 8
    rows = [candidate_records(root / "SrTiO3") for root in roots]
    assert [r["input_sha256"] for r in rows[0]] == [r["input_sha256"] for r in rows[1]]
    assert [r["attempt"] for r in rows[0]] == [r["attempt"] for r in rows[1]]
    assert {r["candidate_id"] for r in rows[0]}.isdisjoint(r["candidate_id"] for r in rows[1])


@pytest.mark.parametrize(
    "target,attempts,mode,status,reason,count,success",
    [
        (9, 20, "good", "STOPPED", "inputs_exhausted", 8, 8),
        (4, 3, "good", "STOPPED", "attempt_budget", 3, 3),
        (2, 20, "alternate", "DONE", "target_reached", 4, 2),
        (None, 3, "good", "DONE", "inputs_exhausted", 3, 3),
    ],
)
def test_stopping_semantics(tcsp_setup, monkeypatch, target, attempts, mode, status, reason, count, success):
    root = tcsp_setup[0](target=target, attempts=attempts)
    monkeypatch.setenv("FAKE_MODE", mode)
    result = run_formula(root, "SrTiO3")
    assert (result["status"], result["reason"], result["attempted"], result["converged"]) == (
        status,
        reason,
        count,
        success,
    )


def test_generate_only_then_existing_replay(tcsp_setup, fake_ap):
    create, calls, _, _ = tcsp_setup
    root = create(generate_only=True, attempts=20)
    result = run_formula(root, "SrTiO3")
    assert result["generated"] == 8 and result["converged"] == 0 and result["reason"] == "inputs_exhausted"
    manifest = read_run(root)
    output = Path(manifest["spec"]["output_dir"]) / "SrTiO3"
    assert not (output / "generation-orig").exists()
    assert all(
        "original_path" not in row and "original_sha256" not in row for row in candidate_records(root / "SrTiO3")
    )
    assert not fake_ap[1].exists()  # no AP or calculator needed for finite generation-only commits
    replay = prepare_run(
        root.parent / "replay",
        RelaxationConfig("ase", "ase:fake"),
        RunOptions(20, 3),
        formulas=["SrTiO3"],
        input_candidates=root,
        ap_executable=str(fake_ap[0]),
        output_dir=root.parent / "replayed",
    )
    assert run_formula(replay, "SrTiO3")["converged"] == 8
    assert len(calls.read_text().splitlines()) == 1


@pytest.mark.parametrize("limit,expected", [(None, 2), (1, 1)])
@pytest.mark.parametrize(
    "formula,template_id,template_formula,states,mapping",
    [
        (
            "GaCo",
            "mp-2444",
            "Ga1Rh1",
            {"GaCo": {"Ga": -3, "Co": 3}, "Ga1Rh1": {"Ga": 3, "Rh": -3}},
            {"Rh": "Ga", "Ga": "Co"},
        ),
        ("PaO", "mp-1476", "Sc1S1", {"PaO": {"Pa": 2, "O": -2}, "Sc1S1": {"Sc": 2, "S": -2}}, {"S": "O", "Sc": "Pa"}),
    ],
)
def test_failed_real_templates_generate_export_commit_and_resume(
    tcsp_setup, fake_ap, monkeypatch, limit, expected, formula, template_id, template_formula, states, mapping
):
    from cryoxplorer.evaluation.matching import load_structure

    create, calls, _, resources = tcsp_setup
    fixtures = Path(__file__).resolve().parents[1] / "fixtures/tcsp"
    template = Structure.from_file(fixtures / f"{template_id}.cif")
    database = "material_id,full_formula,source_database\n"
    database += f"self,{formula},test\nbroken,{template_formula},test\n"
    database += f"{template_id},{template_formula},test\nreplica,{template_formula},test\n"
    (resources / "data/data.csv").write_text(database)
    (resources / "data/mixed_data4/broken.cif").write_text("deliberate invalid CIF")
    for name in [template_id, "replica"]:
        shutil.copyfile(fixtures / f"{template_id}.cif", resources / f"data/mixed_data4/{name}.cif")
    elements = dict.fromkeys(symbol for prediction in states.values() for symbol in prediction)
    (resources / "data/matscholar-embedding.json").write_text(
        json.dumps({symbol: [index] for index, symbol in enumerate(elements)})
    )
    monkeypatch.setenv("PREP_FORMULA_STATES", json.dumps(states))
    root = create(formula=formula, attempts=limit, topn=1, generate_only=True, ap_executable="no-such-ap")
    result = run_formula(root, formula)
    assert result["status"] == "DONE" and result["generated"] == result["attempted"] == expected
    rows = candidate_records(root / formula)
    assert len(rows) == expected and all(row["status"] == "GENERATED" for row in rows)
    state = json.loads((root / formula / ".prepared/prepared.json").read_text())
    assert [r["candidate_id"] for r in rows] == [Path(entry["path"]).stem for entry in state["entries"]]
    assert len({row["candidate_id"] for row in rows}) == expected
    for row in rows:
        structure = load_structure(artifact_path(root / formula, row["input_path"]))
        assert len(structure) == len(template) == 2
        assert [site.specie.symbol for site in structure] == [mapping[site.specie.symbol] for site in template]
        assert structure.composition == Composition(formula)
        np.testing.assert_allclose(structure.lattice.matrix, template.lattice.matrix, rtol=0, atol=1e-8)
        np.testing.assert_allclose(structure.frac_coords, template.frac_coords, rtol=0, atol=1e-8)
    frozen = root / formula / ".prepared"
    state = json.loads((frozen / "prepared.json").read_text())
    assert state["generated_count"] == 2 and len(state["entries"]) == expected
    (error,) = state["candidate_errors"]
    assert error["formula"] == formula and error["template_id"] == "broken" and error["error"]
    assert "TCSP candidate rejected" in (root / formula / "generation.log").read_text()
    assert not list((frozen / "candidates").glob("*.json"))  # Errors persist even without optional metadata.
    assert not fake_ap[1].exists()
    before = (frozen / "prepared.json").read_bytes()
    before_rows = rows
    assert run_formula(root, formula)["generated"] == expected
    assert (frozen / "prepared.json").read_bytes() == before
    assert candidate_records(root / formula) == before_rows
    assert len(calls.read_text().splitlines()) == 1


def test_all_corrupt_templates_fail_generation_without_commits(tcsp_setup):
    create, _, _, resources = tcsp_setup
    for path in (resources / "data/mixed_data4").glob("*.cif"):
        path.write_text("deliberate invalid CIF")
    root = create(generate_only=True)
    result = run_formula(root, "SrTiO3")
    assert result["status"] == "FAILED" and result["generated"] == result["attempted"] == 0
    assert not candidate_records(root / "SrTiO3") and not (root / "SrTiO3/.prepared").exists()
    log = (root / "SrTiO3/generation.log").read_text()
    assert "No valid TCSP candidates for Sr1Ti1O3" in log
    assert all(f'"template_id": "b{i}"' in log for i in range(8))


@pytest.mark.parametrize("mode", ["empty", "fail"])
def test_failed_preparation_is_explicit_and_retryable(tcsp_setup, monkeypatch, mode):
    create, calls, _, _ = tcsp_setup
    root = create()
    monkeypatch.setenv("PREP_MODE", mode)
    result = run_formula(root, "SrTiO3")
    assert result["status"] == "FAILED" and result["reason"].startswith("generation_")
    assert result["attempted"] == 0 and not (root / "SrTiO3/.prepared").exists()
    assert (
        mode == "empty"
        and "No TCSP candidates" in (root / "SrTiO3/generation.log").read_text()
        or (mode == "fail" and "deliberate generation failure" in (root / "SrTiO3/generation.log").read_text())
    )
    monkeypatch.setenv("PREP_MODE", "good")
    assert run_formula(root, "SrTiO3")["attempted"] == 8
    assert len(calls.read_text().splitlines()) == 2


def test_preparation_timeout_is_bounded(tcsp_setup, monkeypatch):
    root = tcsp_setup[0](timeout=2)
    monkeypatch.setenv("PREP_MODE", "slow")
    started = time.monotonic()
    result = run_formula(root, "SrTiO3")
    assert result["status"] == "FAILED" and result["reason"] == "generation_candidate_timeout"
    assert result["attempted"] == 0 and time.monotonic() - started < 10
    from cryoxplorer import ap

    assert not ap.active_process(root / "SrTiO3/.preparing")


def test_sigterm_during_preparation_and_resume(tcsp_setup, monkeypatch):
    create, calls, _, _ = tcsp_setup
    root = create()
    monkeypatch.setenv("PREP_MODE", "slow")
    process = subprocess.Popen(
        [sys.executable, "-m", "cryoxplorer.worker", str(root), "--index", "0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10
        while not calls.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert calls.exists()
        process.send_signal(signal.SIGTERM)
        output, _ = process.communicate(timeout=10)
        assert process.returncode == 130, output
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    assert cached_progress(root / "SrTiO3")["reason"] == "interrupted"
    assert progress(root / "SrTiO3")["attempted"] == 0
    monkeypatch.setenv("PREP_MODE", "good")
    assert run_formula(root, "SrTiO3")["attempted"] == 8


def test_frozen_input_and_resource_corruption_rejected(tcsp_setup):
    create, calls, _, resources = tcsp_setup
    root = create(attempts=1)
    assert run_formula(root, "SrTiO3")["attempted"] == 1
    frozen = root / "SrTiO3/.prepared"
    cell = frozen / json.loads((frozen / "prepared.json").read_text())["entries"][0]["path"]
    cell.write_text("corrupted")
    result = run_formula(root, "SrTiO3")
    assert result["status"] == "FAILED" and "hash" in result["reason"]
    assert len(calls.read_text().splitlines()) == 1
    other = create()
    (resources / "data/data.csv").write_text("changed")
    result = run_formula(other, "SrTiO3")
    assert result["status"] == "FAILED" and "resource changed" in result["reason"]
    assert len(calls.read_text().splitlines()) == 1


def test_cli_automatic_config_and_custom_override(tcsp_setup, fake_ap, tmp_path):
    _, calls, config, resources = tcsp_setup
    base = [
        "run",
        "--generator",
        "tcsp",
        "--formula",
        "SrTiO3",
        "--backend",
        "ase",
        "--calculator",
        "ase:fake",
        "--ap-executable",
        str(fake_ap[0]),
        "--no-progress",
    ]
    for index, extra in enumerate(([], ["--generator-config", str(config)])):
        root = tmp_path / f"cli-{index}"
        args = [*base, *extra, "--run-dir", str(root), "--output-dir", str(tmp_path / f"cli-output-{index}")]
        assert cli.main(args) == 0
        assert read_run(root)["spec"]["generator_config"]["resource_root"] == str(resources)
        assert progress(root / "SrTiO3")["attempted"] == 8
        assert "target_successes" not in read_run(root)["spec"]
        assert read_run(root)["spec"]["num_structures"] is None
        assert read_run(root)["spec"]["generator_config"]["topn"] == 10
    assert len(calls.read_text().splitlines()) == 2


def test_ambiguous_original_formulas_rejected(tcsp_setup, fake_ap, tmp_path):
    with pytest.raises(ValueError, match="Different original formulas"):
        prepare_run(
            tmp_path / "ambiguous",
            RelaxationConfig("ase", "ase:fake"),
            formulas=["SrTiO3", "Sr1Ti1O3"],
            generator="tcsp",
            generator_config=tcsp_setup[2],
            ap_executable=str(fake_ap[0]),
            output_dir=tmp_path / "unused",
        )


def test_prepared_checkpoint_survives_parent_interruption(tcsp_setup, monkeypatch):
    create, calls, _, _ = tcsp_setup
    root = create(attempts=1)
    original = Path.rename

    def interrupted(path, destination):
        if path.name == ".preparing":
            raise OSError("simulated interruption after successful preparation")
        return original(path, destination)

    monkeypatch.setattr(Path, "rename", interrupted)
    assert run_formula(root, "SrTiO3")["status"] == "FAILED"
    assert (root / "SrTiO3/.preparing/prepared.json").is_file()
    monkeypatch.setattr(Path, "rename", original)
    assert run_formula(root, "SrTiO3")["attempted"] == 1
    assert len(calls.read_text().splitlines()) == 1


def test_legacy_frozen_names_and_partial_commits_resume_unchanged(tcsp_setup, monkeypatch):
    from cryoxplorer import ap

    create, calls, _, _ = tcsp_setup
    root = create(attempts=8)
    rename = Path.rename

    def stop_before_freeze(path, destination):
        if path.name == ".preparing":
            raise OSError("interrupt before freezing")
        return rename(path, destination)

    monkeypatch.setattr(Path, "rename", stop_before_freeze)
    assert run_formula(root, "SrTiO3")["status"] == "FAILED"
    monkeypatch.setattr(Path, "rename", rename)
    preparing = root / "SrTiO3/.preparing"
    state = json.loads((preparing / "prepared.json").read_text())
    # Reconstruct a historical checkpoint in this disposable directory, before any candidate is committed.
    for i, entry in enumerate(state["entries"], 1):
        legacy = f"candidates/candidate_{i:04d}.cell"
        (preparing / entry["path"]).rename(preparing / legacy)
        entry["path"] = legacy
    state.pop("preparation_hash")
    state["preparation_hash"] = hashlib.sha256(canonical(state).encode()).hexdigest()
    write_json(preparing / "prepared.json", state)
    checkpoint_bytes = (preparing / "prepared.json").read_bytes()
    execute = ap.execute
    cancelled = threading.Event()

    def stop_after_batch(record, work, operation, size, cancel, **kwargs):
        outcome = execute(record, work, operation, size, cancel, **kwargs)
        cancelled.set()
        return outcome

    monkeypatch.setattr(ap, "execute", stop_after_batch)
    assert run_formula(root, "SrTiO3", cancelled)["status"] == "STOPPED"
    committed = {p: p.read_bytes() for p in (root / "SrTiO3/records").glob("a*.json")}
    assert len(committed) == 3
    assert [r["candidate_id"] for r in candidate_records(root / "SrTiO3")] == [
        f"candidate_{i:04d}" for i in range(1, 4)
    ]
    monkeypatch.setattr(ap, "execute", execute)
    monkeypatch.setenv("PREP_MODE", "fail")  # Recovery must not invoke generation again.
    assert run_formula(root, "SrTiO3")["converged"] == 8
    assert [r["candidate_id"] for r in candidate_records(root / "SrTiO3")] == [
        f"candidate_{i:04d}" for i in range(1, 9)
    ]
    assert all(p.read_bytes() == data for p, data in committed.items())
    assert (root / "SrTiO3/.prepared/prepared.json").read_bytes() == checkpoint_bytes
    assert len(calls.read_text().splitlines()) == 1


def test_committed_preparation_cannot_be_lost_and_regenerated(tcsp_setup):
    import shutil

    create, calls, _, _ = tcsp_setup
    root = create(attempts=1)
    assert run_formula(root, "SrTiO3")["attempted"] == 1
    shutil.rmtree(root / "SrTiO3/.prepared")
    result = run_formula(root, "SrTiO3")
    assert result["status"] == "FAILED" and "refusing regeneration" in result["reason"]
    assert len(calls.read_text().splitlines()) == 1


def test_tcsp_slurm_script_uses_shared_worker(tcsp_setup, monkeypatch):
    import cryoxplorer.slurm.execution as execution
    import cryoxplorer.slurm.status as status_module
    from cryoxplorer.slurm.execution import submit
    from cryoxplorer.slurm.scheduler import SchedulerQuery

    create, calls, _, _ = tcsp_setup
    root = create(attempts=1)
    monkeypatch.setattr(status_module, "query_jobs", lambda *args: SchedulerQuery({}))
    monkeypatch.setattr(execution, "submit_job", lambda command: "101")
    submit(root)
    output = subprocess.run(
        ["bash", str(root / "worker.sbatch"), str(root), "0"],
        env={**os.environ, "SLURM_ARRAY_TASK_ID": "0", "SLURM_ARRAY_JOB_ID": "101"},
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert output.returncode == 0, (output.stdout, output.stderr)
    assert progress(root / "SrTiO3")["converged"] == 1
    assert len(calls.read_text().splitlines()) == 1


def test_generation_obeys_total_time_budget(tcsp_setup, monkeypatch):
    root = tcsp_setup[0](budget=0.2)
    monkeypatch.setenv("PREP_MODE", "slow")
    result = run_formula(root, "SrTiO3")
    assert result["status"] == "STOPPED" and result["reason"] == "time_budget"
    assert result["attempted"] == 0


def test_cancel_after_freeze_reuses_candidates_on_resume(tcsp_setup, fake_ap, monkeypatch, tmp_path):
    create, calls, _, _ = tcsp_setup
    root = create()
    marker = tmp_path / "ap-ready"
    monkeypatch.setenv("FAKE_MODE", "interrupt")
    monkeypatch.setenv("FAKE_MARKER", str(marker))
    process = subprocess.Popen(
        [sys.executable, "-m", "cryoxplorer.worker", str(root), "--index", "0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 15
        while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert marker.exists()
        process.send_signal(signal.SIGTERM)
        output, _ = process.communicate(timeout=10)
        assert process.returncode == 130, output
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    rows = candidate_records(root / "SrTiO3")
    assert len(rows) == 1 and rows[0]["status"] == "CONVERGED"
    monkeypatch.setenv("FAKE_MODE", "good")
    assert run_formula(root, "SrTiO3")["attempted"] == 8
    assert len(calls.read_text().splitlines()) == 1
    ap_calls = [json.loads(line) for line in fake_ap[1].read_text().splitlines()]
    assert ap_calls[1]["attempts"] == [2, 3]


def test_new_model_files_after_configuration_freeze_are_rejected(tcsp_setup):
    create, calls, _, resources = tcsp_setup
    root = create()
    (resources / "BERTOS/trained_models/ICSD_CN/new-weights").write_text("new model could change loading")
    result = run_formula(root, "SrTiO3")
    assert result["status"] == "FAILED" and result["attempted"] == 0
    assert "resources changed since run preparation" in (root / "SrTiO3/generation.log").read_text()
    assert not calls.exists()


def test_explicit_generator_yaml_rejected_for_replay(tcsp_setup, fake_ap):
    create, _, config, _ = tcsp_setup
    root = create(generate_only=True)
    assert run_formula(root, "SrTiO3")["generated"] == 8
    with pytest.raises(ValueError, match="does not apply"):
        prepare_run(
            root.parent / "bad-replay",
            RelaxationConfig("ase", "ase:fake"),
            formulas=["SrTiO3"],
            input_candidates=root,
            generator_config=config,
            ap_executable=str(fake_ap[0]),
        )


def test_corrupted_preparation_state_fails_without_regeneration(tcsp_setup):
    create, calls, _, _ = tcsp_setup
    root = create(attempts=1)
    assert run_formula(root, "SrTiO3")["attempted"] == 1
    (root / "SrTiO3/.prepared/prepared.json").write_text("[]")
    result = run_formula(root, "SrTiO3")
    assert result["status"] == "FAILED" and "Invalid frozen preparation" in result["reason"]
    assert len(calls.read_text().splitlines()) == 1


def test_airss_csv_original_formula_column_keeps_original_behavior(tmp_path, fake_ap):
    source = tmp_path / "input.csv"
    source.write_text("formula,original_formula\nSi,note1\nSi,note2\n")
    seed = tmp_path / "seed.cell"
    seed.write_text("#VARVOL=20\n")
    root = prepare_run(
        tmp_path / "airss",
        RelaxationConfig("ase", "ase:fake"),
        RunOptions(1),
        csv_paths=[source],
        seed_cell=seed,
        ap_executable=str(fake_ap[0]),
        output_dir=tmp_path / "airss-output",
    )
    assert read_run(root)["spec"]["generation_formulas"] == {"Si": "Si"}
    assert run_formula(root, "Si")["attempted"] == 1


@pytest.mark.parametrize("limit,expected", [(None, 8), (3, 3), (20, 8)])
def test_native_generation_then_ordered_retention_without_ap(tcsp_setup, fake_ap, limit, expected):
    create, calls, _, _ = tcsp_setup
    root = create(attempts=limit, generate_only=True, metadata=True, ap_executable="no-such-ap-executable")
    manifest = read_run(root)
    assert manifest["spec"]["ap_executable"] is None
    assert manifest["software"]["ap_launcher_sha256"] is None
    assert not {"max_attempts", "target_successes", "time_budget_seconds"} & manifest["spec"].keys()
    result = run_formula(root, "SrTiO3")
    assert (
        result["status"],
        result["reason"],
        result["attempted"],
        result["generated"],
        result["candidate_count"],
    ) == ("DONE", "inputs_exhausted", expected, expected, expected)
    frozen = root / "SrTiO3/.prepared"
    state = json.loads((frozen / "prepared.json").read_text())
    assert state["generated_count"] == 8 and len(state["entries"]) == expected
    assert len(list((frozen / "candidates").glob("*.cell"))) == expected
    metadata = [json.loads(p.read_text())["metadata"] for p in sorted((frozen / "candidates").glob("*.json"))]
    assert [row["template_id"] for row in metadata] == [f"b{i}" for i in range(expected)]
    assert not fake_ap[1].exists()
    before = (frozen / "prepared.json").read_bytes()
    assert run_formula(root, "SrTiO3")["generated"] == expected
    assert (frozen / "prepared.json").read_bytes() == before
    assert len(calls.read_text().splitlines()) == 1


@pytest.mark.parametrize("limit", [None, 20, 3])
def test_completed_finite_generator_is_not_resubmitted(tcsp_setup, monkeypatch, limit):
    import cryoxplorer.slurm.execution as execution
    import cryoxplorer.slurm.status as status_module
    from cryoxplorer.slurm.execution import submit
    from cryoxplorer.slurm.scheduler import SchedulerQuery

    root = tcsp_setup[0](attempts=limit, generate_only=True)
    assert run_formula(root, "SrTiO3")["status"] == "DONE"
    monkeypatch.setattr(status_module, "query_jobs", lambda *args: SchedulerQuery({}))

    def forbidden(*args):
        raise AssertionError("A completed finite candidate set cannot be submitted again")

    monkeypatch.setattr(execution, "submit_job", forbidden)
    assert submit(root) == []
    assert not (root / "worker.sbatch").exists()


def test_default_topn_and_runtime_selection_are_frozen(tcsp_setup, fake_ap, tmp_path):
    _, _, config, _ = tcsp_setup
    root = prepare_run(
        tmp_path / "default-topn",
        RelaxationConfig("ase", "ase:fake"),
        formulas=["SrTiO3"],
        generator="tcsp",
        generator_config=config,
        generate_only=True,
        ap_executable="not-installed",
        output_dir=tmp_path / "default-output",
    )
    assert read_run(root)["spec"]["num_structures"] is None
    assert read_run(root)["spec"]["generator_config"]["topn"] == 10
    with pytest.raises(ValueError, match="topn"):
        prepare_run(tmp_path / "airss-topn", RelaxationConfig("ase", "ase:fake"), formulas=["Si"], topn=1)


@pytest.mark.parametrize("limit,expected", [(None, 8), (3, 3)])
def test_local_cli_pure_tcsp_needs_no_ap(tcsp_setup, fake_ap, tmp_path, limit, expected):
    _, calls, config, _ = tcsp_setup
    root = tmp_path / "local-no-ap"
    args = [
        "run",
        "--generator",
        "tcsp",
        "--formula",
        "SrTiO3",
        "--generator-config",
        str(config),
        "--ap-executable",
        "not-installed",
        "--max_running_time",
        "30",
        "--run-dir",
        str(root),
        "--output-dir",
        str(tmp_path / "local-output"),
        "--no-progress",
    ]
    if limit is not None:
        args += ["--num-structures", str(limit)]
    assert cli.main(args) == 0
    rows = candidate_records(root / "SrTiO3")
    assert len(rows) == expected and all(row["status"] == "GENERATED" for row in rows)
    assert json.loads(calls.read_text()) == {"formula": "SrTiO3", "topn": 10}
    assert not fake_ap[1].exists()


def test_legacy_root_only_run_keeps_frozen_config_and_full_pool(tcsp_setup, monkeypatch):
    create, calls, config, resources = tcsp_setup
    root = create(target=9, attempts=8)
    record = read_run(root)
    record["spec"]["generator_config"] = {"resource_root": str(resources), "topn": 1, "save_metadata": False}
    record["config_hash"] = hashlib.sha256(canonical(record["spec"]).encode()).hexdigest()
    write_json(root / "run.json", record)
    before = (root / "run.json").read_bytes()
    result = run_formula(root, "SrTiO3")
    # The historical budget check precedes exhaustion; do not reinterpret that old stopping policy.
    assert (result["status"], result["reason"], result["attempted"]) == ("STOPPED", "attempt_budget", 8)
    config.write_text("topn: invalid-in-new-yaml\n")
    monkeypatch.setenv("PREP_MODE", "fail")
    assert run_formula(root, "SrTiO3")["reason"] == "attempt_budget"
    assert len(calls.read_text().splitlines()) == 1
    assert (root / "run.json").read_bytes() == before


def test_progress_activity_tracks_preparation_commit_and_frozen_resume_only(tcsp_setup, monkeypatch):
    import cryoxplorer.workflow as workflow

    create, calls, _, _ = tcsp_setup
    root = create(attempts=3, generate_only=True)
    before = (root / "run.json").read_bytes()
    snapshots = []
    original = workflow.loop.checkpoint

    def observe(directory, counters, state, reason="", **kwargs):
        result = original(directory, counters, state, reason, **kwargs)
        snapshots.append(cached_progress(directory))
        assert "activity" not in result
        return result

    monkeypatch.setattr(workflow.loop, "checkpoint", observe)
    assert run_formula(root, "SrTiO3")["generated"] == 3
    names = [snapshot.get("activity", {}).get("name") for snapshot in snapshots]
    assert "preparing_candidates" in names and "committing_candidates" in names
    ready = [snapshot for snapshot in snapshots if snapshot.get("activity", {}).get("name") == "committing_candidates"]
    assert all(snapshot["candidate_count"] == 3 for snapshot in ready)
    assert "activity" not in cached_progress(root / "SrTiO3")
    assert all("activity" not in record for record in candidate_records(root / "SrTiO3"))
    frozen = root / "SrTiO3/.prepared/prepared.json"
    checkpoint = frozen.read_bytes()
    snapshots.clear()
    monkeypatch.setenv("PREP_MODE", "fail")
    assert run_formula(root, "SrTiO3")["generated"] == 3
    names = [snapshot.get("activity", {}).get("name") for snapshot in snapshots]
    assert "checking_candidates" in names and "preparing_candidates" not in names
    assert len(calls.read_text().splitlines()) == 1
    assert frozen.read_bytes() == checkpoint and (root / "run.json").read_bytes() == before


@pytest.mark.parametrize("topn", [None, 1])
def test_tcsp_task_entry_preserves_native_pool_and_formula(tcsp_setup, tmp_path, fake_ap, topn):
    create, calls, config, _ = tcsp_setup
    task_file = tmp_path / "tcsp-tasks.yaml"
    task_file.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "generator": "tcsp",
                "generator_config": str(config),
                "generator_options": {"topn": topn} if topn is not None else {},
                "tasks": [
                    {
                        "task_id": "independent-template-task",
                        "generation_mode": "formula",
                        "conditions": {"formula": "Sr1Ti1O3"},
                    }
                ],
            }
        )
    )
    root = prepare_run(
        tmp_path / "task-run",
        RelaxationConfig("ase", "ase:fake"),
        RunOptions(num_structures=2),
        task_config=task_file,
        generate_only=True,
        output_dir=tmp_path / "task-output",
    )
    from cryoxplorer.workflow import run_task

    result = run_task(root, "independent-template-task")
    assert result["status"] == "DONE" and result["generated"] == result["produced_count"] == 2
    assert result["generator_reported_count"] == 8
    assert json.loads(calls.read_text()) == {"formula": "Sr1Ti1O3", "topn": topn if topn is not None else 10}
    assert all(
        row["composition"] == {"Sr": 1, "Ti": 1, "O": 3}
        for row in candidate_records(root / "independent-template-task")
    )
