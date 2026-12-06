"""P0 characterization contracts; no real calculators, resources, scheduler or network.

Some tests deliberately capture current limitations (direct API defaults), not desired future behavior.
P1/P2 changes to those contracts require an explicit decision rather than silent drift.
"""

import hashlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from cryoxplorer import ap, records, workflow
from cryoxplorer.evaluation.matching import StructureMatch, match_summary
from cryoxplorer.generation import registry
from cryoxplorer.generation.frozen import freeze_candidates, read_prepared
from cryoxplorer.relaxation.config import RelaxationConfig
from cryoxplorer.store import commits as commit_store


def test_registry_dispatch_preserves_arguments_and_return_identity(tmp_path, monkeypatch):
    captured = []
    returned = {"kind": "candidates", "cells": [tmp_path / "candidate.cell"]}

    def prepare(*args):
        captured.append(args)
        return returned

    monkeypatch.setitem(sys.modules, "p0_adapter", SimpleNamespace(prepare=prepare))
    monkeypatch.setitem(registry.GENERATORS, "p0-probe", registry.GeneratorSpec("candidates", "p0_adapter"))
    config = {"opaque": {"key": "value"}}
    assert registry.prepare_generator("p0-probe", "Sr1Ti1O3", None, tmp_path, config, num_structures=7) is returned
    assert captured == [("Sr1Ti1O3", None, tmp_path, config, 7)]


@pytest.mark.parametrize("topn", [None, 3])
def test_candidate_kind_does_not_inherit_tcsp_topn_policy(tmp_path, monkeypatch, topn):
    # P1 replaces the P0 characterization of TCSP policy leaking into all candidate adapters.
    def normalize(data, path, options):
        assert data == {}
        if options:
            raise ValueError("probe does not accept topn")
        return {}

    adapter = SimpleNamespace(
        normalize_config=normalize,
        resource_files=lambda config: [],
        prepare=lambda *args: pytest.fail("Must not generate"),
    )
    monkeypatch.setitem(sys.modules, "p0_adapter", adapter)
    monkeypatch.setitem(registry.GENERATORS, "p0-probe", registry.GeneratorSpec("candidates", "p0_adapter"))
    kwargs = dict(
        formulas=["Sr1Ti1O3"],
        generator="p0-probe",
        generate_only=True,
        topn=topn,
        ap_executable="p0-ap-must-not-exist",
        output_dir=tmp_path / "structures",
    )
    if topn is not None:
        with pytest.raises(ValueError, match="topn"):
            workflow.prepare_run(tmp_path / "run", RelaxationConfig("ase", "ase:unused"), **kwargs)
        assert not (tmp_path / "run").exists()
        return
    root = workflow.prepare_run(tmp_path / "run", RelaxationConfig("ase", "ase:unused"), **kwargs)
    spec = records.read_run(root)["spec"]
    assert spec["generation_kind"] == "candidates"
    assert spec["generator_config"] == {}
    assert spec["generation_formulas"] == {"SrTiO3": "Sr1Ti1O3"}
    assert spec["ap_executable"] is None and spec["model_hashes"] == {}


@pytest.mark.parametrize("generate_only,status", [(True, "INVALID"), (False, "INVALID")])
def test_ingest_cross_composition_rejected_in_both_modes(make_run, fake_ap, generate_only, status):
    root = make_run(target=None, max_attempts=1, generate_only=generate_only)
    work = root / "Si/.work"
    work.mkdir(parents=True)
    raw = work / "Ge-native.cell"
    raw.write_text(
        "%BLOCK LATTICE_CART\n4 0 0\n0 4 0\n0 0 4\n%ENDBLOCK LATTICE_CART\n"
        "%BLOCK POSITIONS_FRAC\nGe 0 0 0\n%ENDBLOCK POSITIONS_FRAC\n"
    )
    (work / "Ge-native.res").write_text(
        "TITL Ge-native 0 64 -1 0 0 1\nREM ML Relax converged True\nCELL 1 4 4 4 90 90 90\nSFAC Ge\nGe 1 0 0 0 1\nEND\n"
    )
    batch = {
        "formula": "Si",
        "start": 1,
        "size": 1,
        "entries": [{"attempt": 1, "raw": raw.name, "native": raw.stem, "input_sha256": records.digest(raw)}],
    }
    outcome = {"returncode": 0, "reason": "", "interrupted": False, "elapsed_seconds": 0}
    counters = records.progress(work.parent)
    assert workflow._ingest(work, batch, outcome, records.read_run(root), counters) == []
    (row,) = records.candidate_records(work.parent)
    assert row["status"] == status and row["candidate_id"] == "Ge-native"
    assert counters["attempted"] == 1 and counters["converged"] == 0
    assert counters["generated"] == 0
    assert counters["failed"] == 1
    assert "composition disagrees" in row["reason"]
    assert not fake_ap[1].exists()


def test_frozen_identity_does_not_geometrically_deduplicate(tmp_path, result_store, monkeypatch):
    root = result_store()
    directory = root / "Si/.prepared"
    (directory / "candidates").mkdir(parents=True)
    content = b"identical immutable candidate bytes"
    entries = []
    for name in ("first.cell", "second.cell"):
        path = directory / "candidates" / name
        path.write_bytes(content)
        entries.append({"path": "candidates/" + name, "sha256": records.digest(path)})
    manifest = records.read_run(root)
    state = {
        "config_hash": manifest["config_hash"],
        "formula": "Si",
        "resources": {},
        "entries": entries,
        "generated_count": 2,
    }
    state["preparation_hash"] = hashlib.sha256(records.canonical(state).encode()).hexdigest()
    records.write_json(directory / "prepared.json", state)
    monkeypatch.setattr(ap, "execute", lambda *args, **kwargs: pytest.fail("Frozen candidates must not regenerate"))
    import threading

    library, preparation_hash, outcome = freeze_candidates(root, manifest, "Si", threading.Event())
    assert [Path(row["path"]).name for row in library] == ["first.cell", "second.cell"]
    assert preparation_hash == state["preparation_hash"] and outcome is None
    (directory / "candidates/second.cell").write_bytes(b"changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        read_prepared(directory, manifest, "Si")


@pytest.mark.parametrize("change", ["none", "artifact", "request"])
def test_terminal_json_failure_leaves_recoverable_or_rejected_intent(tmp_path, result_store, monkeypatch, change):
    root = result_store()
    directory = root / "Si"
    raw = tmp_path / "native.cell"
    raw.write_bytes(b"frozen input")
    original = commit_store.write_json

    def stop_before_commit(path, value):
        if path.name == "a00000001.json":
            raise RuntimeError("P0 injected terminal commit failure")
        return original(path, value)

    monkeypatch.setattr(commit_store, "write_json", stop_before_commit)
    with pytest.raises(RuntimeError, match="P0 injected"):
        records.commit_candidate(directory, 1, "GENERATED", raw=raw)
    intent = directory / "records/.a00000001.json.pending"
    assert intent.is_file() and not (directory / "records/a00000001.json").exists()
    assert records.progress(directory)["attempted"] == 0
    public = records.artifact_path(directory, "generation/native.cell")
    assert public.read_bytes() == b"frozen input"
    monkeypatch.setattr(commit_store, "write_json", original)
    if change == "artifact":
        public.write_bytes(b"external corruption")
        with pytest.raises(FileExistsError, match="overwrite"):
            records.commit_candidate(directory, 1, "GENERATED", raw=raw)
    elif change == "request":
        raw.write_bytes(b"different request")
        with pytest.raises(ValueError, match="intent"):
            records.commit_candidate(directory, 1, "GENERATED", raw=raw)
    else:
        records.commit_candidate(directory, 1, "GENERATED", raw=raw)
        assert not intent.exists()
        assert records.progress(directory)["generated"] == 1
        assert public.read_bytes() == b"frozen input"
    assert records.progress(directory)["attempted"] == int(change == "none")


@pytest.mark.parametrize(
    "labels,status", [([True, None], "success"), ([False, None], "unknown"), ([False, False], "fail")]
)
def test_formula_summary_mixed_candidate_outcomes(labels, status, tmp_path):
    rows = [
        StructureMatch(
            "Si",
            str(i),
            tmp_path / "ref.cif",
            tmp_path / f"{i}.cell",
            label,
            None,
            None,
            evaluation="parse_error" if label is None else "evaluated",
        )
        for i, label in enumerate(labels)
    ]
    (summary,) = match_summary(rows)
    assert summary["status"] == status
    assert summary["candidate_count"] == 2
    assert summary["evaluated_count"] == sum(label is not None for label in labels)
    assert summary["error_count"] == labels.count(None)
    assert summary["match_count"] == labels.count(True)


def test_direct_prepare_api_still_merges_csv_and_defaults_to_search(tmp_path, fake_ap):
    csvs = [tmp_path / name for name in ("one.csv", "two.csv")]
    for csv in csvs:
        csv.write_text("formula\nSi\n")
    root = workflow.prepare_run(
        tmp_path / "run",
        RelaxationConfig("ase", "ase:fake"),
        csv_paths=csvs,
        ap_executable=str(fake_ap[0]),
        output_dir=tmp_path / "structures",
    )
    spec = records.read_run(root)["spec"]
    assert spec["mode"] == "search" and spec["formulas"] == ["Si"]
    assert len(spec["sources"]) == len(spec["input_rows"]) == 2
    assert not fake_ap[1].exists()
