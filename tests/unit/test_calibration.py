"""End-to-end trial isolation, deadline, cancellation and numerical validation."""

import json
import os
import time
from dataclasses import replace
from uuid import uuid4

import pytest

from cryoxplorer.optimization import trials
from cryoxplorer.optimization.calibration import recommend
from cryoxplorer.optimization.planning import Automatic
from cryoxplorer.relaxation.config import get_relaxation_config
from cryoxplorer.workflow import RunOptions, RunRequest
from cryoxplorer.workflow.request import plan_run


@pytest.fixture
def request_si(tmp_path, fake_ap, monkeypatch):
    monkeypatch.setenv("CRYOX_CACHE_DIR", str(tmp_path / "cache"))
    model = tmp_path / "model"
    model.write_text("weights")
    # Mimic the endpoint sidecar exposed by the instrumented production calculator.
    with fake_ap[0].open("a") as stream:
        stream.write("""
sample = dict(energy=-1.0, forces=[[0.,0.,0.]],stress=[0.]*6)
if os.environ.get("DRIFT") and os.environ["OMP_NUM_THREADS"] == "2":
    sample["forces"][0][1] += 0.01
(work/"endpoints.json").write_text(json.dumps(dict(dtype="float64",initial=sample,final=sample)))
""")
    return RunRequest(
        config=get_relaxation_config("symmetrix", model=model),
        destination=tmp_path / "official",
        output_dir=tmp_path / "output",
        formulas=["Si"],
        seed_text="#NFORM=1\n",
        ap_executable=str(fake_ap[0]),
        options=RunOptions(7),
        optimization=Automatic(2),
    )


def wait_for(workspace, uid):
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        row = trials.status(workspace, uid, results=True)
        if row["status"] in trials.TERMINAL:
            return row
        time.sleep(0.1)
    pytest.fail("Trial worker did not exit")


def test_per_system_trial_no_formal_attempts(request_si, tmp_path, fake_ap):
    uid = uuid4().hex
    request = replace(request_si, formulas=["Si", "Ge"])
    trials.start(tmp_path, uid, request, 30)
    assert trials.start(tmp_path, uid, request, 30)["id"] == uid
    with pytest.raises(ValueError, match="already used"):
        trials.start(tmp_path, uid, request, 20)
    state = wait_for(tmp_path, uid)
    assert state["status"] == "DONE" and state["completed"] == 2, state
    assert not request.output_dir.exists() and not request.destination.exists()
    for name in ("Si", "Ge"):
        records = [json.loads(x) for x in fake_ap[1].read_text().splitlines() if json.loads(x)["formula"] == name]
        assert [r["operation"] for r in records] == ["search", "relax", "relax", "relax"]
        assert [len(r["cpus"]) for r in records[1:]] == [1, 1, 2]
        samples = state["results"][name]["measurements"]
        assert len({s["input"] for s in samples}) == 1
    tuned = replace(request, optimization=Automatic(2, calibration_id=uid))
    plan = plan_run(trials.attach(tmp_path, tuned))[1]["spec"]["optimization"]
    assert plan["calibration_cost"]["completed"] == 2
    assert set(plan["recommendations"]) == {"Si", "Ge"}
    later = uuid4().hex
    trials.start(tmp_path, later, request, 30)
    assert wait_for(tmp_path, later)["results"]["Si"]["source"] == "history"
    with pytest.raises(ValueError, match="changed"):
        trials.attach(tmp_path, replace(tuned, config=replace(tuned.config, pressure_gpa=1.0)))
    path = trials.location(tmp_path, uid) / "results.json"
    path.write_text("{}")
    with pytest.raises(ValueError, match="checksum"):
        trials.status(tmp_path, uid, results=True)
    with pytest.raises(ValueError, match="checksum"):
        trials.attach(tmp_path, tuned)


def test_untrusted_measurements_and_bad_tensors(request_si, tmp_path, monkeypatch):
    monkeypatch.setenv("DRIFT", "1")
    uid = uuid4().hex
    trials.start(tmp_path, uid, request_si, 30)
    state = wait_for(tmp_path, uid)
    assert state["results"]["Si"]["reason"] == "scientific_mismatch"
    assert state["completed"] == 0
    assert (
        trials.attach(
            tmp_path, replace(request_si, optimization=Automatic(2, calibration_id=uid))
        ).optimization.recommendations
        == {}
    )
    for invalid in ("..", "a/../../b", "not-a-uuid"):
        with pytest.raises(ValueError):
            trials.status(tmp_path, invalid)


@pytest.mark.parametrize("cancel", [False, True])
def test_single_deadline_and_cancellation(request_si, tmp_path, monkeypatch, cancel):
    monkeypatch.setenv("FAKE_MODE", "slow_generation")
    uid = uuid4().hex
    trials.start(tmp_path, uid, request_si, 10 if cancel else 1)
    if cancel:
        trials.cancel(tmp_path, uid)
    state = wait_for(tmp_path, uid)
    assert state["status"] == ("CANCELLED" if cancel else "BUDGET")
    assert state["completed"] == 0 and not request_si.destination.exists()
    assert state["elapsed"] <= state["seconds"]
    if not cancel:
        result = trials.attach(tmp_path, replace(request_si, optimization=Automatic(2, calibration_id=uid)))
        assert result.optimization.recommendations == {}


def test_select_fastest_and_steady_state_independently():
    point = dict(energy=-1.0, forces=[[0.0, 0.0, 0.0]], stress=[0.0] * 6)
    base = dict(
        atoms=1,
        status="CONVERGED",
        enthalpy=-1.0,
        input="a",
        endpoints=dict(initial=point, final=point, dtype="float64"),
        initialization=[],
        rss_bytes=8,
    )
    samples = [dict(base, seconds=seconds, threads=n) for n, seconds in ((1, 10), (2, 6), (4, 4))]
    choice = recommend(samples, Automatic(32))
    assert (choice["fastest"], choice["threads"]) == (4, 1)
    assert recommend(samples, Automatic(32, 1))["threads"] == 4
    with pytest.raises(ValueError, match="unequal_warmup"):
        recommend([*samples[:-1], dict(samples[-1], initialization=[{"status": "built"}])], Automatic(32))
    for rows in ([], samples[:-1], [*samples, samples[-1]]):
        with pytest.raises(ValueError, match="incomplete_controls"):
            recommend(rows, Automatic(32))
    with pytest.raises(ValueError, match="scientific_mismatch"):
        recommend([*samples[:-1], dict(samples[-1], enthalpy=float("nan"))], Automatic(32))


def test_calibration_vram_sampler_can_verify_its_own_process(monkeypatch):
    import os

    from cryoxplorer.agent import sampler

    parent = os.getpid()
    start = sampler._stat(parent)[1]
    tree = sampler.process_tree(parent, start, -1)
    query = f"# gpu pid sm fb\n0 {parent} 72 513"
    monkeypatch.setattr(sampler, "_nvidia", lambda *args: query)
    assert sampler.gpu_usage("mock", tree, parent, start) == (72, 513 * 2**20, {"0"})


def test_reject_unsafe_scheduler_cancel(request_si, tmp_path, monkeypatch):
    import os
    from types import SimpleNamespace

    from cryoxplorer.slurm.execution import SlurmOptions

    uid = uuid4().hex
    request = replace(request_si, optimization=Automatic(2, slurm=True))
    options = SlurmOptions(partition="normal", memory="3G")
    seen = []
    monkeypatch.setattr(trials, "submit_job", lambda command: "12345")
    monkeypatch.setattr(trials, "_update_scheduler", lambda *args: {})
    state = trials.start(tmp_path, uid, request, 45, scheduler=options)
    assert state["status"] == "PENDING" and state["gpus"] == 0
    monkeypatch.setattr(
        trials, "_run", lambda command: seen.append(command[0]) or SimpleNamespace(stdout="12345|0|other|elsewhere")
    )
    with pytest.raises(PermissionError, match="verify"):
        trials.cancel(tmp_path, uid)
    assert seen == ["squeue"]
    folder = trials.location(tmp_path, uid)
    assert not (folder / "cancel.json").exists()
    expected = f"12345|{os.getuid()}|cryox-trial-{uid[:12]}|{folder}/trial.sbatch"
    monkeypatch.setattr(trials, "_run", lambda command: seen.append(command[0]) or SimpleNamespace(stdout=expected))
    assert trials.cancel(tmp_path, uid)["status"] == "CANCELLED"
    assert seen == ["squeue", "squeue", "scancel"]
    assert trials.cancel(tmp_path, uid)["status"] == "CANCELLED"
    assert seen.count("scancel") == 1


def test_profile_cannot_cross_budgets_or_sizes(request_si):
    from cryoxplorer.optimization.calibration import _profile_key

    spec = plan_run(request_si)[1]
    hardware = dict(cpu="A", gpu=None)
    details = dict(atom_count=2, composition={"Si": 2})
    exact = _profile_key(spec, hardware, "Si", details, [1, 2])
    spec["spec"]["optimization"]["cpu_budget"] = 3
    assert _profile_key(spec, hardware, "Si", details, [1, 2]) != exact
    spec["spec"]["optimization"]["cpu_budget"] = 2
    assert _profile_key(spec, hardware, "Si", dict(atom_count=3, composition={"Si": 3}), [1, 2]) != exact
    assert _profile_key(spec, {**hardware, "cpu": "B"}, "Si", details, [1, 2]) != exact


def test_actual_charge_updates_only_the_report(monkeypatch, tmp_path):
    """A partial scheduler response cannot replace a complete measured cost."""
    uid = uuid4().hex
    cost = dict(billing_pending=True, elapsed=26.3, cpu_hours=0.0293, gpu_hours=0, queue_seconds=11.9)
    current = dict(end=None, allocated_cpu_hours=0.02, allocated_gpu_hours=0, queue_seconds=12)
    monkeypatch.setattr(trials, "status", lambda *args: current)
    assert trials.charge(tmp_path, uid, cost) == cost
    current.update(end=32, allocated_cpu_hours=0.03)
    billed = trials.charge(tmp_path, uid, cost)
    assert not billed["billing_pending"] and billed["allocated_cpu_hours"] == 0.03
    assert billed["queue_seconds"] == 12 and billed["cpu_hours"] == 0.0293
    assert "allocated_cpu_hours" not in cost and cost["billing_pending"]

    def missing(*_):
        raise FileNotFoundError

    monkeypatch.setattr(trials, "status", missing)
    assert trials.charge(tmp_path, uid, cost) == cost


def test_trial_rejects_a_different_gpu_model(monkeypatch):
    from cryoxplorer.agent import node
    from cryoxplorer.optimization.calibration import machine

    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "2")
    monkeypatch.setattr(node, "_gpus", lambda: ([dict(name="NVIDIA GeForce RTX 4090")], None))
    assert machine(True, "4090")["gpu"] == "NVIDIA GeForce RTX 4090"
    with pytest.raises(ValueError, match="GPU type"):
        machine(True, "5090")
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0,2")
    with pytest.raises(ValueError, match="visible assigned GPU"):
        machine(True, "4090")


@pytest.mark.parametrize("bad", [{"forces": [[0.0, 0.0]]}, {"energy": [1.0]}, {"stress": [0.0]}])
def test_matching_malformed_endpoint_tensors_are_not_controls(bad):
    from cryoxplorer.optimization.calibration import _compare

    point = dict(energy=-1.0, forces=[[0.0, 0.0, 0.0]], stress=[0.0] * 6) | bad
    row = dict(
        input="x",
        atoms=1,
        status="CONVERGED",
        enthalpy=-1.0,
        endpoints={"initial": point, "final": point, "dtype": "float64"},
    )
    assert not _compare(row, row)


def test_progress_writes_do_not_wait_for_durable_storage_but_final_state_does(tmp_path, monkeypatch):
    """A slow heartbeat flush must not stall the supervisor's deadline checks."""
    from cryoxplorer.optimization import trial_worker

    writes = []
    monkeypatch.setattr(os, "fsync", lambda fd: writes.append(json.loads(os.pread(fd, 4096, 0))))
    begin = time.monotonic()
    state = dict(cpus=1, gpus=0, status="RUNNING")
    trial_worker._save(tmp_path, state, begin, None)
    assert trials.read(tmp_path / "state.json") == state
    assert writes == []
    state["status"] = "BUDGET"
    trial_worker._save(tmp_path, state, begin, None, time.monotonic())
    assert writes == [state] and trials.read(tmp_path / "state.json") == state


def test_trial_terminates_uncooperative_ap_inside_budget(tmp_path, request_si, fake_ap):
    """An isolated calibration need not spend five more seconds waiting on SIGTERM."""
    fake_ap[0].write_text(
        "#!/usr/bin/env python3\nimport signal,time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\ntime.sleep(20)\n"
    )
    uid = uuid4().hex
    trials.start(tmp_path, uid, request_si, 4)
    state = wait_for(tmp_path, uid)
    assert state["status"] == "BUDGET" and state["completed"] == 0
    assert state["total_seconds"] <= 4.1


def test_calibration_cli_reconnect_and_cancel_do_not_create_an_experiment(request_si, tmp_path, monkeypatch, capsys):
    from cryoxplorer.cli import main

    uid = uuid4().hex
    monkeypatch.setenv("FAKE_MODE", "slow_generation")
    trials.start(tmp_path, uid, request_si, 20)
    args = [uid, "--workspace", str(tmp_path)]
    assert main(["calibration", "status", *args]) == 0
    assert json.loads(capsys.readouterr().out)["id"] == uid
    assert main(["calibration", "cancel", *args]) == 0
    state = json.loads(capsys.readouterr().out)
    assert state.get("cancelling") or state["status"] == "CANCELLED"
    wait_for(tmp_path, uid)
    assert main(["calibration", "results", *args]) == 0
    end = json.loads(capsys.readouterr().out)
    assert end["status"] == "CANCELLED" and "results" in end
    assert not request_si.destination.exists()
    assert main(["calibration", "status", "../bad", "--workspace", str(tmp_path)]) == 1
    assert "error:" in capsys.readouterr().err
