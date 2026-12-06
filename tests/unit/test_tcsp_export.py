"""Disposable CELL/export/replay tests. No external TCSP resources or real calculators."""

import csv
import hashlib
import json
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from pymatgen.core import Lattice, Structure

from cryoxplorer.generation.tcsp import TCSPGenerator, export_candidates
from cryoxplorer.records import artifact_path, candidate_records, canonical, digest, read_run, write_json
from cryoxplorer.relaxation.config import RelaxationConfig
from cryoxplorer.workflow import RunOptions, prepare_run, run_formula


@pytest.fixture
def sr_candidates():
    coordinates = [[-0.1, 0, 0], [0.5, 0.5, 0.5], [0.5, 0, 0], [0, 0.5, 0], [0, 0, 1.5]]
    return [
        {
            "structure": Structure(
                Lattice(
                    [
                        [4.1234567890123 + i / 100, 0.1234567890123, 0.04],
                        [0, 4.2345678901234, 0.01],
                        [0, 0, 4.3456789012345],
                    ]
                ),
                ["Sr", "Ti", "O", "O", "O"],
                coordinates,
            ),
            "metadata": {
                "template_id": f"template-{i}",
                "candidate_order": i + 1,
                "applied_template_to_query_pairs": [["Ba", "Sr"]],
                "replacement_score": 0.476961105021,
            },
        }
        for i in range(8)
    ]


def assert_roundtrip(path, expected):
    from ase.io import read
    from pymatgen.io.ase import AseAtomsAdaptor

    actual = AseAtomsAdaptor.get_structure(read(path, format="castep-cell", calculator_args={"keyword_tolerance": 3}))
    assert actual.species == expected.species and actual.composition == expected.composition
    np.testing.assert_allclose(actual.lattice.matrix, expected.lattice.matrix, rtol=0, atol=1e-8)
    delta = actual.frac_coords - expected.frac_coords
    np.testing.assert_allclose(delta - np.rint(delta), 0, rtol=0, atol=1e-8)


def test_export_only_cells_and_optional_metadata_are_identical_offline(tmp_path, sr_candidates, monkeypatch):
    from ase.calculators import castep

    def forbidden(*args, **kwargs):
        raise AssertionError("CELL export must not probe CASTEP or start a subprocess")

    monkeypatch.setattr(castep, "import_castep_keywords", forbidden)
    monkeypatch.setattr(castep, "get_castep_version", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    initial = [c["structure"].as_dict() for c in sr_candidates]
    plain = export_candidates(sr_candidates, tmp_path / "plain")
    extra = export_candidates(sr_candidates, tmp_path / "extra", save_metadata=True)
    names = [path.name for path in plain]
    assert all(
        re.fullmatch(rf"SrTiO3-\d{{6}}-\d{{6}}-{i:04d}-[0-9a-f]{{6}}\.cell", name) for i, name in enumerate(names, 1)
    )
    assert sorted(path.name for path in plain[0].parent.iterdir()) == names
    assert len(set(names)) == 8
    assert sorted(extra[0].parent.glob("*.cell")) == extra
    assert len(list(extra[0].parent.glob("*.json"))) == 8
    assert not list(tmp_path.rglob("library.json"))
    for i, (a, b) in enumerate(zip(plain, extra)):
        assert a.read_bytes() == b.read_bytes()
        assert_roundtrip(a, sr_candidates[i]["structure"])
        metadata = json.loads(b.with_suffix(".json").read_text())
        assert metadata == {"export_order": i + 1, "cell_file": b.name, "metadata": sr_candidates[i]["metadata"]}
    assert initial == [c["structure"].as_dict() for c in sr_candidates]


def test_names_keep_order_across_seconds_and_repeated_random_tokens(tmp_path, sr_candidates, monkeypatch):
    import cryoxplorer.generation.export as module

    ticks = iter(["261108-103015", "261108-103016"])
    monkeypatch.setattr(module, "strftime", lambda fmt: next(ticks))
    monkeypatch.setattr(module, "uuid4", lambda: SimpleNamespace(hex="abcdef" * 6))
    first = export_candidates(sr_candidates, tmp_path / "first")
    second = export_candidates(sr_candidates, tmp_path / "second")
    assert [p.name for p in first] == [f"SrTiO3-261108-103015-{i:04d}-abcdef.cell" for i in range(1, 9)]
    assert first == sorted(first) and second == sorted(second)
    assert {p.name for p in first}.isdisjoint(p.name for p in second)


def test_names_use_reduced_formula_and_expand_order_width(tmp_path, sr_candidates, monkeypatch):
    from ase import io
    from ase.calculators import castep
    from pymatgen.io.ase import AseAtomsAdaptor

    structure = sr_candidates[0]["structure"].copy()
    structure.make_supercell([2, 1, 1])
    atoms = AseAtomsAdaptor.get_atoms(structure)
    # Keep the boundary test about filenames; avoid 10,000 CELL conversions or calculator instances.
    monkeypatch.setattr(castep, "Castep", lambda **kwargs: None)
    monkeypatch.setattr(AseAtomsAdaptor, "get_atoms", lambda value: atoms)
    monkeypatch.setattr(AseAtomsAdaptor, "get_structure", lambda value: structure)
    monkeypatch.setattr(io, "write", lambda stream, *args, **kwargs: stream.write("test cell"))
    monkeypatch.setattr(io, "read", lambda *args, **kwargs: atoms)
    paths = export_candidates([{"structure": structure}] * 10000, tmp_path / "many")
    assert paths == sorted(paths) and len({p.name for p in paths}) == 10000
    assert re.fullmatch(r"SrTiO3-\d{6}-\d{6}-00001-[0-9a-f]{6}\.cell", paths[0].name)
    assert re.fullmatch(r"SrTiO3-\d{6}-\d{6}-10000-[0-9a-f]{6}\.cell", paths[-1].name)


def test_renaming_does_not_change_cell_bytes(tmp_path, sr_candidates):
    from ase.calculators.castep import Castep
    from ase.io import write
    from pymatgen.io.ase import AseAtomsAdaptor

    paths = export_candidates(sr_candidates, tmp_path / "new")
    for i, (candidate, path) in enumerate(zip(sr_candidates, paths), 1):
        atoms = AseAtomsAdaptor.get_atoms(candidate["structure"])
        atoms.calc = Castep(keyword_tolerance=3, check_castep_version=False)
        original = tmp_path / f"candidate_{i:04d}.cell"
        with original.open("x") as stream:
            write(stream, atoms, format="castep-cell", positions_frac=True, precision=16)
        assert path.read_bytes() == original.read_bytes()


def test_no_overwrite_and_metadata_is_not_required(tmp_path, sr_candidates):
    candidates = [{"structure": c["structure"]} for c in sr_candidates]
    directory = tmp_path / "output"
    paths = export_candidates(candidates, directory)
    original = {p: p.read_bytes() for p in paths}
    with pytest.raises(FileExistsError):
        export_candidates(candidates, directory, save_metadata=True)
    assert original == {p: p.read_bytes() for p in paths}
    assert len(list(directory.iterdir())) == 8
    malformed = [{"structure": candidates[0]["structure"], "metadata": {"not_json": object()}}]
    export_candidates(malformed, tmp_path / "ignored")
    with pytest.raises(TypeError):
        export_candidates(malformed, tmp_path / "invalid-json", save_metadata=True)
    assert not (tmp_path / "invalid-json").exists()


def test_empty_invalid_structure_and_symlink_are_refused(tmp_path, sr_candidates):
    with pytest.raises(ValueError, match="No TCSP candidates"):
        export_candidates([], tmp_path / "empty")
    bad = Structure(Lattice.cubic(4), [{"Sr": 0.5, "Ba": 0.5}], [[0, 0, 0]])
    with pytest.raises(ValueError, match="Invalid export structure"):
        export_candidates([{"structure": bad}], tmp_path / "disordered")
    assert not (tmp_path / "disordered").exists()
    parent = tmp_path / "real"
    parent.mkdir()
    (tmp_path / "link").symlink_to(parent)
    with pytest.raises(ValueError, match="symlink"):
        export_candidates(sr_candidates, tmp_path / "link/output")
    assert not list(parent.iterdir())


def test_roundtrip_mismatch_removes_only_new_export_files(tmp_path, sr_candidates, monkeypatch):
    from ase import io

    read = io.read

    def changed(*args, **kwargs):
        atoms = read(*args, **kwargs)
        atoms.positions[0, 0] += 0.01
        return atoms

    directory = tmp_path / "failed"
    monkeypatch.setattr(io, "read", changed)
    with pytest.raises(ValueError, match="fractional coordinates"):
        export_candidates(sr_candidates, directory)
    assert not directory.exists()
    monkeypatch.setattr(io, "read", read)
    assert len(export_candidates(sr_candidates, directory)) == 8


def prepare_replay(
    tmp_path, fake_ap, monkeypatch, sr_candidates, *, metadata=False, target=None, budget=20, chunk=3, legacy=False
):
    monkeypatch.setenv("FAKE_PARSE_CELL", "1")
    source = tmp_path / "input"
    cells = export_candidates(sr_candidates, source / "SrTiO3/generation", save_metadata=metadata)
    if legacy:
        for i, cell in enumerate(cells, 1):
            original = cell.with_name(f"candidate_{i:04d}.cell")
            cell.rename(original)
            if metadata:
                cell.with_suffix(".json").rename(original.with_suffix(".json"))
    if metadata:
        # Deliberately unreadable sidecars: replay must not parse or depend on them.
        for path in (source / "SrTiO3/generation").glob("*.json"):
            path.write_text("not JSON")
    root = prepare_run(
        tmp_path / "run",
        RelaxationConfig("ase", "ase:fake"),
        RunOptions(num_structures=budget, chunk_size=chunk, candidate_timeout=15),
        formulas=["SrTiO3"],
        input_candidates=source,
        ap_executable=str(fake_ap[0]),
        output_dir=tmp_path / "structures",
    )
    if target is not None:
        record = read_run(root)
        spec = record["spec"]
        spec["target_successes"] = target
        spec["max_attempts"] = spec.pop("num_structures")
        spec["time_budget_seconds"] = spec.pop("max_running_time")
        record["config_hash"] = hashlib.sha256(canonical(spec).encode()).hexdigest()
        write_json(root / "run.json", record)
    return root, source


@pytest.mark.parametrize("metadata", [False, True])
@pytest.mark.parametrize("legacy", [False, True])
def test_mock_replay_reads_cells_batches_records_and_ignores_sidecars(
    tmp_path, fake_ap, monkeypatch, sr_candidates, metadata, legacy
):
    root, source = prepare_replay(tmp_path, fake_ap, monkeypatch, sr_candidates, metadata=metadata, legacy=legacy)

    def no_generation(*args, **kwargs):
        raise AssertionError("Replay must not call TCSP")

    monkeypatch.setattr(TCSPGenerator, "generate", no_generation)
    spec = read_run(root)["spec"]
    assert spec["mode"] == "replay" and len(spec["libraries"]["SrTiO3"]) == 8
    assert all(set(entry) == {"path", "sha256"} for entry in spec["libraries"]["SrTiO3"])
    result = run_formula(root, "SrTiO3")
    assert result["status"] == "DONE" and result["reason"] == "inputs_exhausted"
    assert result["attempted"] == result["converged"] == 8
    records = candidate_records(root / "SrTiO3")
    assert [r["candidate_id"] for r in records] == [
        p.stem for p in sorted((source / "SrTiO3/generation").glob("*.cell"))
    ]
    for row in records:
        assert row["atom_count"] == 5
        assert row["composition"] == {"Sr": 1, "Ti": 1, "O": 3}
        assert "template_id" not in row and "generation" not in row
        assert row["input_sha256"] == digest(source / "SrTiO3/generation" / (row["candidate_id"] + ".cell"))
        for key, suffix in (("input_path", ".cell"), ("result_path", ".res")):
            path = artifact_path(root / "SrTiO3", row[key])
            assert path.is_file() and path.name == row["candidate_id"] + suffix
        assert row["native_id"] == row["candidate_id"]
    calls = [json.loads(line) for line in fake_ap[1].read_text().splitlines()]
    assert [len(c["attempts"]) for c in calls] == [3, 3, 2]
    assert all(c["operation"] == "relax" for c in calls)
    run_formula(root, "SrTiO3")
    assert len(fake_ap[1].read_text().splitlines()) == 3


def test_selection_and_match_csv_reference_committed_names(tmp_path, fake_ap, monkeypatch, sr_candidates):
    from cryoxplorer.evaluation.matching import match_benchmark_csv, write_match_csv
    from cryoxplorer.evaluation.selection_cli import main as select

    root, _ = prepare_replay(tmp_path, fake_ap, monkeypatch, sr_candidates)
    assert run_formula(root, "SrTiO3")["converged"] == 8
    rows = candidate_records(root / "SrTiO3")
    ids = {r["candidate_id"] for r in rows}
    output = tmp_path / "selected.csv"
    assert select(["--run", str(root), "--formula", "SrTiO3", "--top-n", "8", "--output", str(output)]) == 0
    selected = list(csv.DictReader(output.open()))
    assert {r["candidate_id"] for r in selected} == ids
    assert all(Path(r["result_path"]).is_file() and Path(r["result_path"]).stem == r["candidate_id"] for r in selected)
    reference = tmp_path / "reference.cif"
    sr_candidates[0]["structure"].to(filename=str(reference))
    inputs = tmp_path / "references.csv"
    inputs.write_text(f"formula,reference_cif\nSrTiO3,{reference}\n")
    matched = write_match_csv(match_benchmark_csv(inputs, root, stage="both"), tmp_path / "matched.csv")
    matches = list(csv.DictReader(matched.open()))
    assert len(matches) == 16 and {r["candidate_id"] for r in matches} == ids
    assert all(
        Path(r["candidate_path"]).is_file() and Path(r["candidate_path"]).stem == r["candidate_id"] for r in matches
    )


def test_interrupted_publication_keeps_names_and_reuses_intent(tmp_path, fake_ap, monkeypatch, sr_candidates):
    from cryoxplorer.store import commits as commit_store

    root, source = prepare_replay(tmp_path, fake_ap, monkeypatch, sr_candidates)
    original = commit_store.atomic_bytes

    def interrupted(path, data):
        original(path, data)
        if path.parent.name == "generation":
            raise RuntimeError("interrupted after candidate publication")

    monkeypatch.setattr(commit_store, "atomic_bytes", interrupted)
    assert run_formula(root, "SrTiO3")["status"] == "FAILED"
    assert (root / "SrTiO3/records/.a00000001.json.pending").is_file()
    names = [p.name for p in sorted((source / "SrTiO3/generation").glob("*.cell"))]
    monkeypatch.setattr(commit_store, "atomic_bytes", original)
    assert run_formula(root, "SrTiO3")["converged"] == 8
    assert [r["candidate_id"] + ".cell" for r in candidate_records(root / "SrTiO3")] == names
    assert not list((root / "SrTiO3/records").glob("*.pending"))


@pytest.mark.parametrize(
    "target,budget,chunk,mode,attempted,converged,status,reason",
    [
        (9, 20, 3, "good", 8, 8, "STOPPED", "inputs_exhausted"),
        (4, 3, 2, "good", 3, 3, "STOPPED", "attempt_budget"),
        (2, 20, 3, "alternate", 4, 2, "DONE", "target_reached"),
    ],
)
def test_replay_stopping_conditions(
    tmp_path, fake_ap, monkeypatch, sr_candidates, target, budget, chunk, mode, attempted, converged, status, reason
):
    root, _ = prepare_replay(tmp_path, fake_ap, monkeypatch, sr_candidates, target=target, budget=budget, chunk=chunk)
    monkeypatch.setenv("FAKE_MODE", mode)
    result = run_formula(root, "SrTiO3")
    assert (result["attempted"], result["converged"], result["status"], result["reason"]) == (
        attempted,
        converged,
        status,
        reason,
    )


def test_sigterm_recovery_preserves_completed_tcsp_cell_and_mock_result(tmp_path, fake_ap, monkeypatch, sr_candidates):
    root, _ = prepare_replay(tmp_path, fake_ap, monkeypatch, sr_candidates)
    marker = tmp_path / "ready"
    monkeypatch.setenv("FAKE_MODE", "interrupt")
    monkeypatch.setenv("FAKE_MARKER", str(marker))
    process = subprocess.Popen(
        [sys.executable, "-B", "-m", "cryoxplorer.worker", str(root), "--index", "0"],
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
        output, _ = process.communicate(timeout=15)
        assert process.returncode == 130, output
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    first = candidate_records(root / "SrTiO3")[0]
    preserved = artifact_path(root / "SrTiO3", first["result_path"]).read_bytes()
    monkeypatch.setenv("FAKE_MODE", "good")
    assert run_formula(root, "SrTiO3")["converged"] == 8
    assert artifact_path(root / "SrTiO3", first["result_path"]).read_bytes() == preserved
    calls = [json.loads(line) for line in fake_ap[1].read_text().splitlines()]
    assert calls[1]["attempts"] == [2, 3]
