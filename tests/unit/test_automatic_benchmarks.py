"""Numerical evidence and isolated lifecycle checks for the benchmark processes."""

from types import SimpleNamespace

import pytest
from scripts.benchmark_airsspy_variants import _finalize_owned_backend, differences


def test_nonfinite_missing_or_shape_drift_is_never_a_speedup():
    def data(forces):
        point = dict(energy=-1, forces=forces, stress=[0.0] * 6)
        return {"one": dict(initial=point, final=point)}

    ref = data([[0, 0, 0]])
    other = data([[1e-5, 0, 0]])
    assert differences(ref, other) == {"energy": 0, "forces": 1e-5, "stress": 0}
    for invalid in ({}, data([]), data([0, 0, 0]), data([[0, float("nan"), 0]])):
        with pytest.raises(ValueError):
            differences(ref, invalid)


def test_isolated_finalization_must_leave_live_evaluators_alone():
    busy = [object()]
    initialized = [True]
    native = SimpleNamespace(
        _kokkos_is_initialized=lambda: initialized[0],
        _kokkos_live_object_count=lambda: len(busy),
        _finalize_kokkos=lambda: initialized.clear() or initialized.append(False),
    )
    assert _finalize_owned_backend(native)["reason"] == "evaluators_alive"
    assert initialized[0]
    busy.clear()
    assert _finalize_owned_backend(native) == {"finalized": True, "live": 0}
    assert not _finalize_owned_backend(native)["finalized"]


def test_monitoring_and_gpu_comparisons_never_run_at_import(monkeypatch):
    from scripts.benchmark_automatic import main, matrix

    monkeypatch.delenv("SLURM_JOB_ID", raising=False)
    monkeypatch.setattr("sys.argv", ["bench", "inputs", "destination"])
    with pytest.raises(RuntimeError, match="Slurm"):
        main()
    assert {r[1] for r in matrix(True)} == {"small", "16", "64"}
