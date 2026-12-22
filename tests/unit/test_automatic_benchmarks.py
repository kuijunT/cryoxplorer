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


def test_local_variants_require_an_explicit_clock_and_bounded_affinity(tmp_path, monkeypatch):
    from scripts.benchmark_airsspy_variants import _deadline

    monkeypatch.delenv("SLURM_JOB_ID", raising=False)
    monkeypatch.setenv("SYMMETRIX_JIT_CACHE", str(tmp_path / "jit"))
    monkeypatch.setattr("time.time", lambda: 100.0)
    monkeypatch.setattr("os.sched_getaffinity", lambda _: {9})
    with pytest.raises(RuntimeError, match="Slurm"):
        _deadline(None, parallel=False)
    with pytest.raises(ValueError, match="positive"):
        _deadline(0, parallel=False)
    with pytest.raises(ValueError, match="four"):
        _deadline(180, parallel=True)
    assert _deadline(180, parallel=False) == 280
    monkeypatch.setattr("os.sched_getaffinity", lambda _: set(range(64)))
    with pytest.raises(ValueError, match="one"):
        _deadline(180, parallel=False)
    monkeypatch.setattr("os.sched_getaffinity", lambda _: {2, 3, 4, 5})
    assert _deadline(120, parallel=True) == 220
    monkeypatch.setenv("SLURM_JOB_ID", "1234")
    monkeypatch.setenv("SLURM_JOB_END_TIME", "500")
    with pytest.raises(ValueError, match="Slurm"):
        _deadline(120, parallel=True)
    assert _deadline(None, parallel=True) == 410
    monkeypatch.delenv("SYMMETRIX_JIT_CACHE")
    with pytest.raises(RuntimeError, match="JIT"):
        _deadline(None, parallel=False)


@pytest.mark.parametrize("cuda", [True, False])
def test_paired_validation_checks_all_endpoints_and_disjoint_cpu_masks(tmp_path, monkeypatch, cuda):
    import json
    import time

    from scripts import benchmark_airsspy_variants as variants

    monkeypatch.setattr("os.sched_getaffinity", lambda _: {3, 5, 9, 11})
    monkeypatch.setenv("SLURM_CPUS_PER_TASK", "4")
    source = tmp_path / "library"
    source.mkdir()
    reference = tmp_path / "native"
    reference.mkdir()
    for index in range(34):
        (source / f"s-{index:03d}.cell").write_text("cell")
    changed = False

    def run(path, model, library, variant, device, deadline, *, cpus):
        point = dict(energy=-1, forces=[[0.0, 0.0, 0.0]], stress=[0.0] * 6)
        names = [cell.stem for cell in library.glob("*.cell")]
        path.mkdir(exist_ok=True)
        samples = {name: {"initial": point, "final": point} for name in names}
        (path / "endpoints.json").write_text(json.dumps({"samples": samples}))
        return dict(
            exit_code=0, complete=True, outputs=dict.fromkeys(names, 1), steps=dict.fromkeys(names, int(changed))
        )

    standard = run(reference, None, source, "", "", None, cpus=[])
    (reference / "metrics.json").write_text(json.dumps(standard))
    monkeypatch.setattr(variants, "_run", run)
    variants._validate_parallel(tmp_path, None, source, cuda, time.time() + 300)
    for workers, width, size in variants._validation_groups(cuda):
        assert not cuda or workers == 1
        paths = tmp_path.glob(f"w{workers}-t{width}-b{size}-*/metrics.json")
        metrics = [json.loads(p.read_text()) for p in paths]
        assert sum(len(m["outputs"]) for m in metrics) == 34
        assert all(m["consistent"] and len(m["outputs"]) <= size for m in metrics)
        assert len({cpu for m in metrics for cpu in m["cpus"]}) == workers * width

    changed = True
    with pytest.raises(ValueError, match="Scientific mismatch"):
        variants._validate_parallel(tmp_path, None, source, cuda, time.time() + 300)


def test_offline_verification_refuses_missing_duplicate_or_drifted_candidates():
    from scripts.verify_automatic_report import _validate_candidates

    order = ["0" * 64, "1" * 64, "2" * 64, "3" * 64]
    cases = {("test", "Si"): (2, "small")}
    first = dict(
        case="test", task="Si", input_sha256=order[0], atoms=4, status="CONVERGED", attempt=1, enthalpy_eV_atom=-1
    )
    second = dict(first, input_sha256=order[3], attempt=2)
    assert _validate_candidates([second, first], cases, order) == {"count": 2, "distinct_inputs": 2}
    for data in (
        [first],
        [first, first],
        [second, dict(first, attempt=3)],
        [first, dict(second, input_sha256=order[1])],
    ):
        with pytest.raises(ValueError):
            _validate_candidates(data, cases, order)
    for value in (-0.9, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            _validate_candidates([first, dict(first, attempt=2, enthalpy_eV_atom=value)], cases, order)


def test_offline_verification_counts_failed_jobs_once_and_rejects_incomplete_bills():
    from scripts.verify_automatic_report import _accounting

    row = dict(job="12_0", state="FAILED", allocated_s=900, cpus=4, gpus=1, core_h=1, gpu_h=0.25)
    assert _accounting([row]) == dict(core_h=1, gpu_h=0.25, states={"FAILED": 1})
    for data in ([row, row], [dict(row, state="RUNNING")], [dict(row, gpu_h=0)]):
        with pytest.raises(ValueError):
            _accounting(data)


def test_separate_direct_measurements_cannot_double_count_one_gpu():
    from scripts.verify_automatic_report import _direct_cost

    case = dict(
        case="direct-1",
        host="worker",
        executor="direct",
        affinity="[2, 3]",
        cpus=2,
        gpus=1,
        start_utc="2026-12-19T01:00:00+00:00",
        end_utc="2026-12-19T01:03:00+00:00",
        elapsed_s=180,
        limit_s=200,
        exit=0,
        core_h=0.1,
        gpu_h=0.05,
    )
    assert _direct_cost([case]) == dict(count=1, core_h=0.1, gpu_h=0.05)
    cpu = dict(case, case="cpu", gpus=0, gpu_h=0.0, affinity="[5, 6]")
    assert _direct_cost([case, cpu]) == dict(count=2, core_h=0.2, gpu_h=0.05)
    for changes in ({"elapsed_s": 200}, {"cpus": 3}, {"affinity": "[1, 1]"}, {"gpus": 2}, {"core_h": 0}):
        with pytest.raises(ValueError):
            _direct_cost([{**case, **changes}])
    with pytest.raises(ValueError, match="overlap"):
        _direct_cost([case, dict(case, case="direct-2", affinity="[1, 5]")])


def test_report_distinguishes_overlapping_work_from_queued_arrays():
    from scripts.verify_automatic_report import _worker_times

    task = dict(case="bench", task="Si")
    run = dict(task, parts=2, active_union_s=15, worker_sum_minus_union_s=5)
    stamp = "2026-12-18T10:00:"
    first = dict(task, part=0, start_utc=stamp + "00+00:00", end_utc=stamp + "10+00:00")
    second = dict(task, part=1, start_utc=stamp + "05+00:00", end_utc=stamp + "15+00:00")
    batch = dict(task, part=0, ap_end_utc=stamp + "08+00:00", seconds=3)
    assert _worker_times([run], [first, second], [batch])["bench/Si"] == dict(active_s=15, concurrent_s=5)
    for spans in ([first], [first, first, second], [first, dict(second, start_utc=first["end_utc"])]):
        with pytest.raises(ValueError):
            _worker_times([run], spans, [batch])
    with pytest.raises(ValueError, match="outside"):
        _worker_times([run], [first, second], [dict(batch, seconds=10)])
    # A ten-second gap when neither card is assigned is not active wall time.
    queued = dict(second, start_utc=stamp + "20+00:00", end_utc=stamp + "30+00:00")
    serial = dict(run, active_union_s=20, worker_sum_minus_union_s=0)
    assert _worker_times([serial], [first, queued], [batch])["bench/Si"] == dict(active_s=20, concurrent_s=0)


def test_gpu_rates_require_full_warm_batches_during_overlap():
    from scripts.verify_automatic_report import _gpu_windows

    def stamp(second):
        return f"2026-12-18T10:00:{second:02}+00:00"

    def span(part, start, end):
        return dict(case="dual", task="Si", part=part, start_utc=stamp(start), end_utc=stamp(end))

    def batch(part, end):
        return dict(
            case="dual",
            task="Si",
            part=part,
            seconds=9,
            ap_end_utc=stamp(end - 1),
            finished_utc=stamp(end),
            warm="True",
            failures=0,
            reason="",
            priority="False",
            batch_size=10,
        )

    run = dict(case="dual", task="Si", cuda=2, gpu_model="test", parts=2)
    spans = [span(0, 0, 32), span(1, 5, 40)]
    batches = [batch(0, 10), batch(0, 20), batch(1, 21), batch(1, 35)]
    first = _gpu_windows([run], spans, batches)["dual/Si"]
    assert first["samples"] == 20
    assert first["seconds"] == 11
    assert first["per_hour"] == pytest.approx(20 * 3600 / 11)
    # The leading and trailing batches only partly overlap the other worker.
    for edit in ({"warm": "False"}, {"batch_size": 9}, {"failures": 1}, {"reason": "interrupted"}):
        changed = [*batches[:2], {**batches[2], **edit}, batches[3]]
        assert _gpu_windows([run], spans, changed)["dual/Si"] is None
    assert _gpu_windows([run], [span(0, 0, 20), span(1, 20, 40)], batches)["dual/Si"] is None
    # Two active workers do not imply simultaneous AP work.
    assert _gpu_windows([run], spans, [batch(0, 15), batch(1, 26)])["dual/Si"] is None
