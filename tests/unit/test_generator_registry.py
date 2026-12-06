"""P1 adapter contracts: static dispatch, configuration ownership and resource identity."""

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from cryoxplorer.config.generators import load_generator_config
from cryoxplorer.generation import registry
from cryoxplorer.records import digest


def test_registry_is_lazy_and_protocols_are_explicit():
    script = """
import sys
from cryoxplorer.generation.registry import generator_kind
assert generator_kind('airss') == 'seed'
assert generator_kind('tcsp') == 'candidates'
assert not any(m.startswith(('torch', 'transformers', 'cryoxplorer.generation.tcsp')) for m in sys.modules)
"""
    subprocess.run([sys.executable, "-B", "-c", script], check=True, env=os.environ.copy())


@pytest.mark.parametrize("operation", [registry.generator_kind, registry.generator_adapter])
def test_unknown_generator_is_rejected(operation):
    with pytest.raises(ValueError, match="Unknown generator"):
        operation("not-a-generator")


def test_unknown_protocol_is_rejected():
    with pytest.raises(ValueError, match="protocol"):
        registry.GeneratorSpec("diffusion", "unused")


@pytest.mark.parametrize(
    "result",
    [
        None,
        {},
        {"kind": "seed", "seed": "not-a-path"},
        {"kind": "candidates", "cells": []},
        {"kind": "candidates", "cells": ["not-a-path"]},
    ],
)
def test_invalid_preparation_contract_is_rejected(tmp_path, monkeypatch, result):
    adapter = SimpleNamespace(prepare=lambda *args: result)
    monkeypatch.setitem(sys.modules, "p1_invalid", adapter)
    monkeypatch.setitem(registry.GENERATORS, "probe", registry.GeneratorSpec("candidates", "p1_invalid"))
    with pytest.raises(ValueError, match="preparation"):
        registry.prepare_generator("probe", "Si", None, tmp_path)


def test_seed_contract_preserves_result_identity(tmp_path):
    result = registry.prepare_generator("airss", "Si", b"#FORMULA=C\n#VARVOL=20\n", tmp_path)
    assert result["kind"] == "seed"
    assert result["seed"].read_text() == "#FORMULA=Si\n#VARVOL=20\n"


def test_resource_declaration_uses_existing_digest(tmp_path, monkeypatch):
    resource = tmp_path / "resource"
    resource.write_bytes(b"before")
    adapter = SimpleNamespace(resource_files=lambda config: [resource])
    monkeypatch.setitem(sys.modules, "p1_resources", adapter)
    monkeypatch.setitem(registry.GENERATORS, "probe", registry.GeneratorSpec("candidates", "p1_resources"))
    before = registry.generator_assets("probe", {})
    assert before == {str(resource): digest(resource)}
    resource.write_bytes(b"after")
    assert registry.generator_assets("probe", {}) != before
    resource.unlink()
    with pytest.raises(FileNotFoundError):
        registry.generator_assets("probe", {})


@pytest.mark.parametrize("topn", [0, -1, True, 1.5, "3"])
def test_tcsp_owns_runtime_topn_validation(topn):
    from cryoxplorer.generation.tcsp.preparation import normalize_config

    with pytest.raises(ValueError, match="topn"):
        normalize_config({}, None, {"topn": topn})


def test_airss_rejects_unrelated_runtime_options():
    with pytest.raises(ValueError, match="topn"):
        load_generator_config("airss", runtime_options={"topn": 3})


def test_non_tcsp_candidate_progress_uses_registered_name():
    from cryoxplorer.progress import ProgressDisplay

    spec = {
        "mode": "generate",
        "formulas": ["Si"],
        "generation_kind": "candidates",
        "generator": "p1-fake",
        "generator_config": {"candidate_count": 3},
        "num_structures": 3,
    }
    with ProgressDisplay(spec, enabled=False) as display:
        display.update(
            [{"formula": "Si", "status": "RUNNING", "attempted": 0, "activity": {"name": "preparing_candidates"}}]
        )
        assert display.totals == {"Si": None}
        assert "P1-FAKE" in display.detail and "TCSP" not in display.detail
        assert "topn" not in display.detail
