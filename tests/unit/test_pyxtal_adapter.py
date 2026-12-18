"""Fake upstream sampling; real CELL, symmetry, freezing and Workflow contracts."""

import subprocess
import sys
from importlib.metadata import PackagePath
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import yaml
from pymatgen.core import Lattice, Structure

from cryoxplorer.generation import pyxtal as adapter


@pytest.fixture
def sampler(tmp_path, monkeypatch):
    root = tmp_path / "package"
    files = [PackagePath("pyxtal/__init__.py"), PackagePath("pyxtal/database/wyckoff_list.csv")]
    for file in files:
        path = root / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fake upstream resource")
    package = SimpleNamespace(version="1.1.5", files=files, locate_file=lambda path: root / path)
    monkeypatch.setattr(adapter, "distribution", lambda name: package)
    modes, calls = [], []

    class Incompatible(Exception):
        pass

    class Crystal:
        def from_random(self, **kwargs):
            calls.append(kwargs)
            mode = modes.pop(0) if modes else "valid"
            if mode == "incompatible":
                raise Incompatible("incompatible multiplicity")
            if mode == "exhausted":
                raise RuntimeError("bounded search exhausted")
            self.valid = mode != "invalid"
            a = 5.6 + kwargs["random_state"].random()
            fcc = np.array([[0, 0, 0], [0, 0.5, 0.5], [0.5, 0, 0.5], [0.5, 0.5, 0]])
            self.structure = Structure(
                Lattice.cubic(a), ["Na"] * 4 + ["Cl"] * 4, np.concatenate([fcc, (fcc + 0.5) % 1])
            )
            if mode == "composition":
                self.structure.replace(0, "K")
            if mode == "symmetry":
                self.structure.translate_sites([0], [0.1, 0, 0], frac_coords=True)

        def to_pymatgen(self, resort):
            assert resort is False
            return self.structure

    monkeypatch.setitem(sys.modules, "pyxtal", SimpleNamespace(pyxtal=Crystal, __file__=str(root / files[0])))
    monkeypatch.setitem(sys.modules, "pyxtal.msg", SimpleNamespace(Comp_CompatibilityError=Incompatible))
    config = adapter.normalize_config({"space_group": 225, "formula_units": 4, "seed": 2718}, tmp_path / "p.yaml", {})
    return config, modes, calls, root / files[0]


def test_registration_remains_lazy():
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from cryoxplorer.generation.registry import generator_kind; "
            "assert generator_kind('pyxtal') == 'candidates'; "
            "assert 'pyxtal' not in sys.modules and 'torch' not in sys.modules",
        ],
        check=True,
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("space_group", 0),
        ("space_group", 231),
        ("space_group", True),
        ("space_group", 1.2),
        ("formula_units", 0),
        ("formula_units", False),
        ("seed", -1),
        ("seed", 2**32),
        ("seed", True),
        ("max_count", 0),
        ("max_count", "10"),
    ],
)
def test_invalid_config(sampler, field, value):
    with pytest.raises(ValueError, match=field):
        adapter.normalize_config({"space_group": 225, "seed": 1, field: value}, Path("p.yaml"), {})


def test_required_unknown_and_cli_fields(sampler):
    for data in [{"space_group": 225}, {"seed": 1}, {"space_group": 225, "seed": 1, "unknown": 1}]:
        with pytest.raises(ValueError):
            adapter.normalize_config(data, Path("p.yaml"), {})
    with pytest.raises(ValueError, match="topn"):
        adapter.normalize_config({}, Path("p.yaml"), {"topn": 10})


def test_workbench_generation_factors_and_tolerances(sampler, tmp_path, monkeypatch):
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

    _, _, calls, _ = sampler
    options = {"factor": 1.35, "t_factor": 0.9, "symprec": 0.015, "angle_tolerance": 2.4}
    base = {"space_group": 225, "formula_units": 4, "seed": 22}
    config = adapter.normalize_config(base | options, Path("p.yaml"), {})
    seen = []
    original = SpacegroupAnalyzer.__init__

    def inspect(self, structure, **kwargs):
        seen.append(kwargs)
        original(self, structure, **kwargs)

    monkeypatch.setattr(SpacegroupAnalyzer, "__init__", inspect)
    adapter.prepare("NaCl", None, tmp_path, config)
    assert calls[0]["factor"] == 1.35 and calls[0]["t_factor"] == 0.9
    assert seen[0] == {"symprec": 0.015, "angle_tolerance": 2.4}
    for field in options:
        for invalid in (True, 0, -1, float("nan"), float("inf"), "3"):
            with pytest.raises(ValueError, match=field):
                adapter.normalize_config(base | {field: invalid}, Path("p.yaml"), {})


@pytest.mark.parametrize("formula", ["", "XxCl", "Na0Cl", "Na0.5Cl", "Na-1Cl"])
def test_invalid_formula_never_samples(sampler, tmp_path, formula):
    config, _, calls, _ = sampler
    with pytest.raises(ValueError):
        adapter.prepare(formula, None, tmp_path, config)
    assert calls == [] and not (tmp_path / "candidates").exists()


def test_conditions_are_idempotent_and_keep_cell_counts(sampler):
    config, _, _, _ = sampler
    conditions = adapter.normalize_conditions("formula", {"formula": " Na4Cl4 "}, config)
    assert conditions == {"formula": "Na4Cl4"}
    assert adapter.normalize_conditions("formula", conditions, config) == conditions
    assert adapter._counts("Na4Cl4", 1) == adapter._counts("NaCl", 4) == {"Na": 4, "Cl": 4}
    with pytest.raises(ValueError, match="formula condition"):
        adapter.normalize_conditions("unconditional", {}, config)


@pytest.mark.parametrize("count", [None, 1, 3])
def test_count_rng_and_cell_order(sampler, tmp_path, count):
    from ase.io import read

    from cryoxplorer.candidates import candidate_info

    config, _, calls, _ = sampler
    first = adapter.prepare("NaCl", None, tmp_path / "first", config, count)
    second = adapter.prepare("NaCl", None, tmp_path / "second", config, count)
    n = count or 1
    assert len(first["cells"]) == first["generated_count"] == n
    assert first["candidate_errors"] == []
    assert len(calls) == 2 * n and all(row["numIons"] == [4, 4] for row in calls)
    assert all(row["conventional"] and not row["force_pass"] and row["max_count"] == 10 for row in calls)
    assert len({id(row["random_state"]) for row in calls[:n]}) == 1
    matrices = []
    for index, (a, b) in enumerate(zip(first["cells"], second["cells"]), 1):
        assert f"-{index:04d}-" in a.name and a.parent.name == "candidates"
        assert candidate_info(a)["composition"] == {"Cl": 4, "Na": 4}
        left = read(a, calculator_args={"keyword_tolerance": 3})
        right = read(b, calculator_args={"keyword_tolerance": 3})
        assert np.allclose(left.cell.array, right.cell.array)
        matrices.append(left.cell.array)
    if n > 1:
        assert not np.allclose(matrices[0], matrices[1])


@pytest.mark.parametrize("count", [True, 0, -1, 1.5])
def test_invalid_requested_count(sampler, tmp_path, count):
    with pytest.raises(ValueError, match="num_structures"):
        adapter.prepare("NaCl", None, tmp_path, sampler[0], count)


def test_partial_failures_are_bounded_and_audited(sampler, tmp_path):
    config, modes, calls, _ = sampler
    modes.extend(["exhausted", "symmetry", "composition", "invalid", "valid"])
    result = adapter.prepare("NaCl", None, tmp_path, config, 5)
    assert len(calls) == 5 and len(result["cells"]) == 1 and result["generated_count"] == 3
    assert [row["sample_index"] for row in result["candidate_errors"]] == [1, 2, 3, 4]
    assert [row["reason"] for row in result["candidate_errors"]] == [
        "search_exhausted",
        "space_group_mismatch",
        "invalid_structure",
        "search_exhausted",
    ]


@pytest.mark.parametrize("mode", ["invalid", "exhausted", "composition", "symmetry"])
def test_empty_pool_is_failure(sampler, tmp_path, mode):
    sampler[1].extend([mode] * 2)
    with pytest.raises(ValueError, match="no accepted candidates") as error:
        adapter.prepare("NaCl", None, tmp_path, sampler[0], 2)
    assert '"sample_index": 2' in str(error.value)
    assert len(sampler[2]) == 2 and not (tmp_path / "candidates").exists()


def test_incompatible_formula_aborts_without_retry(sampler, tmp_path):
    sampler[1].append("incompatible")
    with pytest.raises(ValueError, match="incompatible composition.*225"):
        adapter.prepare("NaCl", None, tmp_path, sampler[0], 3)
    assert len(sampler[2]) == 1


def test_symmetry_detection_failure_is_distinct(sampler, tmp_path, monkeypatch):
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

    def fail(self):
        raise ValueError("cannot identify group")

    monkeypatch.setattr(SpacegroupAnalyzer, "get_space_group_number", fail)
    with pytest.raises(ValueError, match="symmetry_detection_failed.*cannot identify group"):
        adapter.prepare("NaCl", None, tmp_path, sampler[0])


def test_resource_identity_tracks_table_and_version(sampler, tmp_path, monkeypatch):
    from cryoxplorer.generation.registry import generator_assets

    config, _, _, source = sampler
    before = generator_assets("pyxtal", config)
    source.write_text("changed resource")
    assert generator_assets("pyxtal", config) != before
    with pytest.raises(ValueError, match="version changed"):
        adapter.resource_files({**config, "pyxtal_version": "other"})


@pytest.mark.parametrize("relax", [False, True])
@pytest.mark.parametrize("task", [False, True])
def test_shared_workflow_freezes_resumes_and_preserves_counts(sampler, tmp_path, monkeypatch, fake_ap, relax, task):
    import threading

    from cryoxplorer import ap, records, workflow
    from cryoxplorer.generation.worker import write_prepared
    from cryoxplorer.relaxation.config import RelaxationConfig

    config, _, calls, _ = sampler
    filename = tmp_path / "generator.yaml"
    filename.write_text(yaml.safe_dump({"space_group": 225, "formula_units": 4, "seed": 2718}))
    inputs = {"formulas": ["NaCl"], "generator": "pyxtal", "generator_config": filename}
    if task:
        tasks = tmp_path / "tasks.yaml"
        tasks.write_text(
            yaml.safe_dump(
                {
                    "version": 1,
                    "generator": "pyxtal",
                    "generator_config": "generator.yaml",
                    "tasks": [{"task_id": "nacl", "generation_mode": "formula", "conditions": {"formula": "NaCl"}}],
                }
            )
        )
        inputs = {"task_config": tasks}
    key = "nacl" if task else "NaCl"
    original = ap.execute

    def execute(record, work, operation, threads, cancelled, **kwargs):
        if operation != "prepare":
            return original(record, work, operation, threads, cancelled, **kwargs)
        write_prepared(record, key, work, adapter.prepare("NaCl", None, work, config, 2))
        return {"returncode": 0, "reason": "", "elapsed_seconds": 0.0}

    monkeypatch.setattr(ap, "execute", execute)
    monkeypatch.setenv("FAKE_PARSE_CELL", "1")
    root = workflow.prepare_run(
        tmp_path / "run",
        RelaxationConfig("ase", "ase:fake"),
        workflow.RunOptions(2),
        generate_only=not relax,
        output_dir=tmp_path / "output",
        ap_executable=str(fake_ap[0]),
        **inputs,
    )
    run = workflow.run_task if task else workflow.run_formula
    assert run(root, key)["status"] == "DONE"
    rows = records.candidate_records(root / key)
    assert len(rows) == len(calls) == 2
    assert {row["status"] for row in rows} == {"CONVERGED" if relax else "GENERATED"}
    if task:
        assert all(row["composition"] == {"Cl": 4, "Na": 4} for row in rows)
    before = {p: p.read_bytes() for p in (root / key / "records").glob("a*.json")}
    assert run(root, key)["status"] == "DONE" and len(calls) == 2
    assert all(path.read_bytes() == content for path, content in before.items())
    from cryoxplorer.generation.frozen import freeze_candidates

    cell = next((root / key / ".prepared/candidates").glob("*.cell"))
    cell.write_text("corrupted frozen CELL")
    with pytest.raises(ValueError, match="hash mismatch"):
        freeze_candidates(root, records.read_run(root), key, threading.Event())
    assert len(calls) == 2
