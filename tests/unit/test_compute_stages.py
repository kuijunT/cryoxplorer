"""Timing, budget, input identity, and numerical checks for the isolated Si study."""

import json
from types import SimpleNamespace

import numpy as np
import pytest
from scripts import benchmark_compute_stages as bench
from scripts import compute_report as report
from scripts import compute_trace


def test_nested_clocks_exclude_children_and_survive_exceptions(monkeypatch):
    wall = iter([0, 1, 4, 6])
    cpu = iter([1, 2, 3, 5])
    monkeypatch.setattr(
        compute_trace, "time", SimpleNamespace(perf_counter=lambda: next(wall), process_time=lambda: next(cpu))
    )
    trace = compute_trace.Trace()
    with pytest.raises(RuntimeError), trace.span("worker"):
        with trace.span("dispatch"):
            raise RuntimeError("child")
    child, parent = trace.rows
    assert (child["wall"], child["own"], child["cpu"]) == (3, 3, 1)
    assert (parent["wall"], parent["own"], parent["own_cpu"]) == (6, 3, 3)
    assert not trace.stack


def test_ap_intervals_do_not_duplicate_worker_or_iteration_time():
    parent = [dict(name="dispatch", start=10, wall=6, own=6, own_cpu=0.01)]
    child = dict(
        rows=[
            dict(name="ap", start=11, wall=4, own=1),
            dict(name="first", own=1),
            dict(name="mace", own=1, parent="first"),
            dict(name="evaluate", own=1),
            dict(name="iteration", wall=3),
        ]
    )
    merged, boot = report.merge_spans(parent, [child], 6.5)
    assert merged[0]["own_cpu"] == 0.01 and parent[0]["own"] == 6
    assert merged[0]["before_ap"] == merged[0]["after_ap"] == 1
    times = report.breakdown(merged)
    assert times["04_ap"] == 3 and times["11_first"] == 2 and times["12_fire"] == 1
    assert sum(times.values()) + boot == 6.5
    with pytest.raises(ValueError, match="outside"):
        report.merge_spans([dict(parent[0], start=12)], [child], 6)
    with pytest.raises(ValueError, match="negative"):
        report.merge_spans(parent, [child], 5)
    with pytest.raises(ValueError):
        report.merge_spans(parent, [], 6)


def test_capture_force_calls_without_extra_evaluations(monkeypatch):
    class Calculator:
        def __init__(self):
            self._dtype = "float64"
            self.n = 0

        def calculate(self):
            self.n += 1
            self.results = {"energy": float(self.n), "forces": np.full((1, 3), self.n), "stress": np.zeros(6)}

    monkeypatch.setenv("SYMMETRIX_BACKEND", "cpu")
    trace = compute_trace.APTrace()
    trace.native = "Si"
    trace._calculator(Calculator)
    calc = Calculator()
    for _ in range(3):
        calc.calculate()
    assert [r["name"] for r in trace.rows] == ["calculator", "first", "evaluate", "evaluate"]
    assert trace.samples["Si"]["initial"]["energy"] == 1
    assert trace.samples["Si"]["final"]["energy"] == 3
    monkeypatch.setenv("SYMMETRIX_BACKEND", "cuda")
    monkeypatch.setattr(trace, "sync", lambda: 42)
    with pytest.raises(RuntimeError, match="42"):
        trace._synchronize()


def test_fixed_crystals_repeat_in_deterministic_order():
    cells = list(bench.crystals())
    assert cells == list(bench.crystals()) and len(cells) == 20
    assert [size for size, _ in cells] == ["16"] * 10 + ["64"] * 10
    assert len(set(cells)) == 20
    for size, content in cells:
        xyz = np.array([line.split()[1:] for line in content.splitlines() if line.startswith("Si ")], dtype=float)
        assert xyz.shape == (int(size), 3)
        assert np.all((xyz >= 0) & (xyz < 1))


def test_prepare_does_not_mutate_or_overwrite(tmp_path, monkeypatch):
    source = tmp_path / "original"
    output = tmp_path / "out"
    target = tmp_path / "benchmark"
    (source / "inputs").mkdir(parents=True)
    (output / "Si").mkdir(parents=True)
    (source / "Si/records").mkdir(parents=True)
    model = tmp_path / "m.model"
    seed = source / "inputs/seed.cell"
    model.write_bytes(b"model")
    seed.write_bytes(b"seed")
    monkeypatch.setattr(bench, "MODEL_SHA", bench.digest(model))
    monkeypatch.setattr(bench, "SEED_SHA", bench.digest(seed))
    bench.save(
        source / "run.json",
        dict(software={}, spec=dict(output_dir=str(output), relaxation={}, model_hashes={str(model): bench.MODEL_SHA})),
    )
    bench.save(source / "Si/progress.json", {})
    for i in range(1, 11):
        path = output / "Si" / f"{i}.cell"
        path.write_text(str(i))
        bench.save(
            source / f"Si/records/a{i}.json",
            dict(
                attempt=i,
                input_path=path.name,
                input_sha256=bench.digest(path),
                result_path=path.name,
                result_sha256=bench.digest(path),
            ),
        )
    with pytest.raises(ValueError, match="overlap"):
        bench.prepare(source / "unsafe", source)
    bench.prepare(target, source)
    with pytest.raises(FileExistsError):
        bench.prepare(target, source)
    library = target / "inputs/smallx10/Si/generation"
    assert [p.read_text() for p in sorted(library.glob("*.cell"))] == [str(i) for i in range(1, 11)] * 10
    assert bench.read(target / "inputs.json")["hashes"]["small"][-1] == bench.digest(output / "Si/10.cell")
    model.write_bytes(b"modified")
    with pytest.raises(ValueError, match="modified"):
        bench.prepare(tmp_path / "other", source)
    link = tmp_path / "symlink"
    link.symlink_to(seed)
    with pytest.raises(ValueError, match="unsafe"):
        bench.checked(link, bench.SEED_SHA)


@pytest.mark.parametrize("device", ["cpu", "cuda"])
def test_matrix_matches_budget_and_selects_uninstrumented(monkeypatch, tmp_path, device):
    runs = []

    def execute(path, cache, case):
        runs.append(case)
        return dict(
            converged=case["count"],
            wall_seconds=1
            if (case["chunk"] == 5 and case["omp"] == 2) or (case["chunk"] == 5 and case["group"].startswith("B"))
            else 3,
        )

    monkeypatch.setattr(bench, "execute", execute)
    bench.matrix(tmp_path, tmp_path, device, bench.time.time() + 2000)
    assert [bench.cache_keys(c["group"]) for c in runs[:6]] == [("m1", "j1"), ("m1", "j2"), ("m2", "j1")] + [
        ("m1", "j1")
    ] * 3
    assert len([r for r in runs if r["group"].startswith("B")]) == 16
    last = runs[-3:]
    assert all(not r["profile"] and r["chunk"] == 5 and r["count"] == 100 and r["limit"] == 600 for r in last)
    assert [r["size"] for r in last] == list(bench.SIZES)
    assert all(r["omp"] == (2 if device == "cpu" else 1) for r in last)
    assert all(r["omp"] <= 4 and r["mkl"] <= r["omp"] for r in runs)
    with pytest.raises(TimeoutError):
        bench.matrix(tmp_path, tmp_path, device, bench.time.time() + 45)
    with pytest.raises(ValueError):
        bench.fastest({})


def test_login_and_unbounded_affinity_are_refused(monkeypatch):
    monkeypatch.delenv("SLURM_JOB_ID", raising=False)
    with pytest.raises(RuntimeError, match="Slurm"):
        bench.check_allocation("gpu")
    monkeypatch.setenv("SLURM_JOB_PARTITION", "gpu")
    monkeypatch.setenv("SLURM_JOB_ID", "1")
    monkeypatch.setenv("SLURM_CPUS_PER_TASK", "4")
    monkeypatch.setattr(bench.os, "sched_getaffinity", lambda _: set(range(5)))
    with pytest.raises(RuntimeError, match="4 allocated"):
        bench.check_allocation("gpu")
    monkeypatch.setattr(bench.os, "sched_getaffinity", lambda _: set(range(4)))
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0,1")
    with pytest.raises(RuntimeError, match="visible GPU"):
        bench.check_allocation("gpu")
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "2")
    bench.check_allocation("gpu")


def test_ledger_keeps_warnings_and_steps(tmp_path):
    log = tmp_path / "ap.log"
    start = dict(event="ap_start", at="t", environment={"SYMMETRIX_BACKEND": "cpu"})
    end = dict(
        event="ap_end", finished_at="t1", elapsed_seconds=2, cpu_seconds=1, peak_rss_mb=4, returncode=0, reason=""
    )
    log.write_text(json.dumps(start) + "\nFIRE: 0\nFIRE: 2\nFIRE: 0\nFIRE: 3\nKokkos::Cuda ERROR\n")
    with pytest.raises(ValueError, match="boundary"):
        report.parse_log(log)
    log.write_text(log.read_text() + json.dumps(end) + "\n")
    calls, steps, warnings = report.parse_log(log)
    assert len(calls) == 1 and steps == [2, 3] and warnings == 1


def test_per_candidate_identity_and_raw_durations():
    items = []
    rows = []
    for i, duration in enumerate((2.5, 9.1), 1):
        name = f"Si-{i}"
        items.append(
            dict(attempt=i, native_id=name, status="CONVERGED", result_path=name, input_sha256=name, committed_at="t")
        )
        for key in ("candidate", "fire", "first", "iteration"):
            rows.append(dict(native=name, name=key, call=1, wall=duration, steps=0, cpu=1))
    case = dict(profile=True, search=False, size="small")
    inputs = dict(hashes={"small": ["Si-1", "Si-2"]})
    result = list(report.candidate_rows("case", items, list(reversed(rows)), [], case, inputs))
    assert [x["relax_s"] for x in result] == [2.5, 9.1]
    case["profile"] = False
    assert all("relax_s" not in x for x in report.candidate_rows("case", items, [], [], case, inputs))
    items[0]["input_sha256"] = "wrong"
    with pytest.raises(ValueError, match="Wrong fixed"):
        list(report.candidate_rows("case", items, rows, [], case, inputs))


def test_validation_matches_hash_and_detects_numerical_changes():
    def dataset(device, sample, status="CONVERGED"):
        run = dict(case=device, device=device, profile=True, search=False, group="D")
        c = dict(native=device, attempt=1, input_sha256="same", status=status, atoms=2, enthalpy_ev=sample["energy"])
        return run, [c], {device: dict(initial=sample, final=sample)}

    a = dict(energy=2.0, forces=[[0.0, 0.0, 0.0]] * 2, stress=[0.0] * 6)
    b = dict(a, energy=2.1, stress=[0.01] * 6)
    data = [dataset("cpu", a), dataset("cuda", b, "NONCONVERGED")]
    rows, _ = report.validation(data, {"hashes": {"small": []}})
    assert len(rows) == 2 and all("status" in r["review"] for r in rows)
    assert rows[0]["initial_energy_ev_atom"] == pytest.approx(0.05)
    assert rows[0]["final_stress_ev_a3"] == 0.01
    b["energy"] = float("nan")
    with pytest.raises(ValueError, match="Invalid"):
        report.validation(data, {"hashes": {"small": []}})


def test_accounting_includes_gpu_cores_and_excludes_queue(monkeypatch):
    monkeypatch.setattr(report.shutil, "which", lambda name: "/usr/bin/sacct")
    header = "JobID|Start|Submit|ElapsedRaw|AllocCPUS|AllocTRES\n"
    row = "1|2026-12-17T12:00:05|2026-12-17T12:00:00|3600|4|cpu=4,gres/gpu=1\n"
    monkeypatch.setattr(report.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=header + row))
    (job,) = report.accounting(["1"])
    assert job["cpu_core_hours"] == 4 and job["gpu_hours"] == 1 and job["queue_s"] == 5
    with pytest.raises(ValueError, match="Incomplete"):
        report.accounting(["2"])
    row = row.replace("|3600|", "|7201|")
    with pytest.raises(ValueError, match="exceeded"):
        report.accounting(["1"])


def test_confirm_reverses_device_and_size_order(tmp_path, monkeypatch):
    cases = []
    monkeypatch.setattr(bench, "execute", lambda path, cache, case: cases.append(case))
    deadline = bench.time.time() + 1000
    with pytest.raises(ValueError, match="GPU"):
        bench.matrix(tmp_path, tmp_path, "cpu", deadline, confirm=True)
    bench.matrix(tmp_path, tmp_path, "cuda", deadline, confirm=True)
    assert len(cases) == 14
    assert [r["device"] for r in cases[:4]] == ["cuda", "cpu", "cpu", "cuda"]
    assert [r["size"] for r in cases[2:8]] == [r["size"] for r in reversed(cases[8:])]
    assert all(r["partition"] == "gpu" for r in cases)


def test_continue_reuses_complete_cases_and_pays_once_for_warmup(tmp_path, monkeypatch):
    old = tmp_path / "cpu-1"
    old.mkdir()
    recorded = []

    def execute(path, cache, case):
        path.mkdir(parents=True)
        bench.save(path / "case.json", case)
        bench.save(path / "timing.json", dict(exit=0))
        progress = dict(status="DONE", attempted=case["count"], converged=case["count"], wall_seconds=1 / case["chunk"])
        bench.save(path / "worker.json", dict(progress=progress))
        recorded.append(case)
        return progress

    monkeypatch.setattr(bench, "execute", execute)
    deadline = bench.time.time() + 1000
    with pytest.raises(ValueError, match="Cold-start"):
        bench.matrix(tmp_path / "cpu-2", tmp_path, "cpu", deadline, previous=old)
    bench.matrix(old, tmp_path, "cpu", deadline)
    recorded.clear()
    for path in old.glob("E-*/timing.json"):
        path.unlink()
    bench.matrix(tmp_path / "cpu-2", tmp_path, "cpu", deadline, previous=old)
    assert [c["group"] for c in recorded] == ["Warm", "E", "E", "E"]
    assert [c["chunk"] for c in recorded[1:]] == [10, 10, 10]


def test_statistics_and_projection_preserve_units_and_exclude_search(tmp_path):
    events = [dict(case="E", name="ap_log", elapsed_seconds=10.0)] * 10
    events.extend(dict(case="E", name="evaluate", wall=n) for n in range(21))
    (tmp_path / "stages.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    results: list[dict] = [
        dict(group=g, case=g, device="cpu", loop_s=t, profile=True, search=False)
        for g, t in [("A1", 100), ("A4a", 4), ("A4b", 5), ("A4c", 8)]
    ]
    results.append(
        dict(group="E", case="E", device="cpu", loop_s=110.0, attempted=100, chunk=10, profile=False, search=False)
    )
    for which in ("fixed", "search"):
        for flag in (True, False):
            results.append(
                dict(
                    case=which + ("-trace" if flag else "-plain"),
                    group="B4",
                    profile=flag,
                    search=which == "search",
                    loop_s=20.4 if flag else 20.0,
                    converged=10,
                    fire_steps=42,
                )
            )
    samples = report.distributions(results, tmp_path)
    report.comparisons(results, samples, tmp_path)
    assert len((tmp_path / "overhead.csv").read_text().splitlines()) == 2
    assert (tmp_path / "estimates.csv").read_text().splitlines()[-1] == "E,10000,11000,11095,11000,11000"
    assert "E,evaluate_s,21,10,10,0,20,19" in (tmp_path / "statistics.csv").read_text()
    capped = next(r for r in results if r["group"] == "E")
    capped.update(attempted=80, loop_s=600.0)
    samples[("E", "ap_s")] = [70.0] * 8 + [24.0]
    report.comparisons(results, samples, tmp_path)
    assert (tmp_path / "estimates.csv").read_text().splitlines()[-1] == "E,10000,75000,75095,72000,72000"


def test_missing_results_and_changed_hash_are_rejected(tmp_path):
    with pytest.raises(ValueError, match="Missing result"):
        report.validate_files(tmp_path, [dict(converged=True)])
    with pytest.raises(ValueError, match="modified"):
        report.validate_files(tmp_path, [dict(converged=False, input_path="missing.cell", input_sha256="not-a-hash")])


def test_ase_and_jit_hooks_record_step_boundaries(monkeypatch):
    class Fire:
        nsteps = 0

        def log(self):
            return self.nsteps

        def run(self):
            self.log()
            self.nsteps = 1
            self.log()
            return True

    trace = compute_trace.APTrace()
    trace._fire(Fire)
    assert Fire().run()
    assert [r.get("step") for r in trace.rows if r["name"] == "iteration"] == [0, 1]
    assert trace.rows[-1]["steps"] == 1
    jit = SimpleNamespace(
        __name__="symmetrix.jit",
        _prepare_compiled_artifact=lambda **kw: SimpleNamespace(status="cached", cache_key="key"),
    )
    trace._install(jit)
    jit._prepare_compiled_artifact(artifact_name="host")
    assert trace.rows[-1]["status"] == "cached"
    monkeypatch.setenv("SYMMETRIX_BACKEND", "cpu")

    class Engine:
        def compute(self):
            return 42

    trace._inner(Engine, "compute", "mace")
    with trace.span("first"):
        assert Engine().compute() == 42
    assert trace.rows[-2]["parent"] == "first"


@pytest.mark.parametrize("search", [False, True])
def test_unprofiled_workflow_and_report_with_fake_ap(tmp_path, monkeypatch, fake_ap, search):
    """Exercise request creation, normal worker, AP log parsing and artifact checks."""
    import io
    import os
    import time

    from cryoxplorer.relaxation.config import get_relaxation_config

    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    assert bench.shutil.which("ap") == str(fake_ap[0])
    monkeypatch.setenv("SYMMETRIX_JIT_CACHE", str(tmp_path / "jit"))
    monkeypatch.setenv("AIRSSPY_SYMMETRIX_CACHE", str(tmp_path / "model-cache"))
    monkeypatch.setattr(bench, "check_allocation", lambda _: None)
    cpu = min(os.sched_getaffinity(0))
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: {cpu})
    monkeypatch.setattr(os, "sched_setaffinity", lambda pid, mask: None)
    model = tmp_path / "model"
    model.write_text("mock")
    seed = tmp_path / "seed.cell"
    seed.write_text("#NFORM=1\n")
    monkeypatch.setattr(bench, "MODEL_SHA", bench.digest(model))
    monkeypatch.setattr(bench, "SEED_SHA", bench.digest(seed))
    library = tmp_path / "inputs/small/Si/generation"
    library.mkdir(parents=True)
    cell = library / "Si-001.cell"
    cell.write_text(
        "%BLOCK LATTICE_CART\n4 0 0\n0 4 0\n0 0 4\n%ENDBLOCK LATTICE_CART\n%BLOCK POSITIONS_FRAC\nSi 0 0 0\n%ENDBLOCK POSITIONS_FRAC\n"
    )
    inputs: dict = dict(
        model=str(model),
        model_sha256=bench.MODEL_SHA,
        seed=bench.SEED_SHA,
        relaxation=get_relaxation_config(model=model).to_dict(),
        hashes={"small": [bench.digest(cell)]},
    )
    bench.save(tmp_path / "inputs.json", inputs)
    path = tmp_path / "testjob" / "testcase"
    path.mkdir(parents=True)
    bench.save(
        path / "case.json",
        dict(
            partition="normal",
            device="cpu",
            size="small",
            omp=1,
            mkl=1,
            count=1,
            chunk=1,
            profile=False,
            search=search,
            limit=30,
        ),
    )
    start = time.perf_counter()
    bench.worker(path)
    bench.save(path / "timing.json", dict(start=start, elapsed=time.perf_counter() - start, exit=0, vram_mib=[]))
    stream = io.StringIO()
    result, candidates, samples = report.summarize(path, inputs, stream)
    assert result["converged"] == result["calls"] == 1
    assert not samples and "relax_s" not in candidates[0]
    assert any(json.loads(line)["name"] == "ap_log" for line in stream.getvalue().splitlines())
    altered = dict(inputs, relaxation=dict(inputs["relaxation"], fmax=0.25))
    with pytest.raises(ValueError, match="unexpected relaxation"):
        report.summarize(path, altered, stream)
    record = bench.read(next((path / "run/Si/records").glob("a*.json")))
    original = path / "output/Si" / record["input_path"]
    original.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="modified"):
        report.summarize(path, inputs, stream)


def test_comparison_figures_require_both_devices_and_all_sizes(tmp_path):
    """Plot only a complete matrix; the temporary synthetic values stay in pytest's directory."""
    from scripts.compute_figures import figures

    matrix = []

    def add(group, device, size="small", search=False):
        matrix.append(
            dict(
                group=group,
                device=device,
                size=size,
                search=search,
                profile=group.startswith("A"),
                loop_s=12.0,
                elapsed_s=15.0,
                seconds_per_attempt=1.2,
                converged_per_hour=3000.0,
                **dict.fromkeys(("10_jit", "08_model", "05_import", "09_init", "12_fire"), 1.0),
            )
        )

    for device in ("cpu", "cuda"):
        for group in ("A1", "A2", "A3", "A4a", "A4b", "A4c"):
            add(group, device)
        for group in ("B1", "B2", "B3", "B4"):
            for search in (True, False):
                add(group, device, search=search)
        for size in bench.SIZES:
            for group in ("C1", "C2", "C3", "C4") if device == "cpu" else ("D",):
                add(group, device, size)
            add("E", device, size)
    report.csv_table(tmp_path / "original.csv", [dict(elapsed_seconds=i + 1) for i in range(10)])
    figures(matrix, tmp_path)
    images = list((tmp_path / "figures").glob("*.png"))
    assert len(images) == 6 and all(p.read_bytes().startswith(b"\x89PNG") for p in images)


def test_incomplete_snapshot_does_not_truncate_verified_report(tmp_path, monkeypatch):
    output = tmp_path / "report"
    output.mkdir()
    trace = output / "stages.jsonl"
    trace.write_text("previous")

    def invalid(root, staging):
        (staging / trace.name).write_text("partial")
        raise ValueError("count mismatch")

    monkeypatch.setattr(report, "_export_data", invalid)
    with pytest.raises(ValueError, match="count mismatch"):
        report.export(tmp_path, output)
    assert list(output.iterdir()) == [trace] and trace.read_text() == "previous"

    def valid(root, staging):
        (staging / trace.name).write_text("complete")
        return []

    monkeypatch.setattr(report, "_export_data", valid)
    report.export(tmp_path, output)
    assert trace.read_text() == "complete"


def test_planned_stop_has_a_separate_marker(tmp_path, monkeypatch):
    monkeypatch.setattr(bench.sys, "argv", ["benchmark", "cpu", str(tmp_path)])
    monkeypatch.setenv("SLURM_JOB_ID", "42")
    # With 297 s left, AIRSSpy would immediately stop without a single result.
    monkeypatch.setenv("SLURM_JOB_END_TIME", str(bench.time.time() + 297))
    monkeypatch.setattr(bench, "check_allocation", lambda _: None)
    monkeypatch.setattr(bench, "environment", lambda: dict(job="42"))
    monkeypatch.setattr(bench.os, "umask", lambda mode: None)
    bench.main()
    reason = bench.read(tmp_path / "cpu-42/early-stop.json")["reason"]
    assert "A1-small" in reason
