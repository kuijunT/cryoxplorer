"""Safety, reproducibility and integration checks for the stdio workbench agent."""

import io
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from cryoxplorer.agent import MAX_MESSAGE, artifacts, manager, planning, serve
from cryoxplorer.agent.resources import Resources, identifier
from cryoxplorer.agent.service import Agent
from cryoxplorer.store import artifact_path, commit_candidate, commit_path, read_run, write_json


@pytest.fixture
def site(tmp_path, fake_ap, monkeypatch):
    model = tmp_path / "weights"
    model.write_bytes(b"test checkpoint")
    buildcell = tmp_path / "buildcell"
    buildcell.write_text("#!/bin/sh\nexit 1\n")
    buildcell.chmod(0o700)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    return Resources(tmp_path / "workspace", (tmp_path,), models={"M": model})


def _data():
    return {
        "id": uuid4().hex,
        "settings": {
            "name": "Si · test",
            "formulas": ["Si"],
            "seed": "#FORMULA=Ge\n#NFORM=1\n#SLACK=0.25\n",
            "workers": 1,
            "options": {"num_structures": 2, "candidate_timeout": 20},
            "relaxation": {"backend": "symmetrix", "model": "M"},
        },
    }


def _import(agent, root):
    uid = uuid4().hex
    entry = agent.handle("import", {"id": uid, "name": "History", "path": str(root)})
    assert entry["imported"] and entry["settings"] is None
    return uid


def _commit(root, attempt=1, status="CONVERGED", *, keep=False):
    raw = root / f"Si-{attempt}.cell"
    raw.write_text(
        "%BLOCK LATTICE_CART\n4 0 0\n0 4 0\n0 0 4\n%ENDBLOCK LATTICE_CART\n"
        "%BLOCK POSITIONS_FRAC\nSi 0 0 0\nSi .5 .5 .5\n%ENDBLOCK POSITIONS_FRAC\n"
    )
    res = raw.with_suffix(".res")
    res.write_text(
        f"TITL {raw.stem} 0.001 64 -9 0 0 2 (P1)\nREM ML Relax converged {status == 'CONVERGED'}\n"
        "CELL 1 4 4 4 90 90 90\nSFAC Si\nSi 1 0 0 0 1\nSi 1 .5 .5 .5 1\nEND\n"
    )
    return commit_candidate(root / "Si", attempt, status, raw=raw, result=res, keep_trajectory=keep)


@pytest.mark.parametrize("suffix", ["traj", "extxyz"])
def test_trajectory_uses_only_recorded_values(site, result_store, monkeypatch, suffix):
    from ase import Atoms
    from ase.calculators.singlepoint import SinglePointCalculator
    from ase.io import write

    root = result_store()
    first = Atoms("Si2", scaled_positions=[[0, 0, 0], [0.5, 0.5, 0.5]], cell=[4, 4, 4], pbc=True)
    second = first.copy()
    second.positions[1, 2] = 1.8
    second.calc = SinglePointCalculator(second, energy=-8.0, forces=[[0, 3, 4], [0, 0, 0]])
    write(root / f"Si-1.{suffix}", [first, second])
    _commit(root, keep=True)
    agent = Agent(site)
    uid = _import(agent, root)
    pick = agent.handle("records", {"id": uid})["rows"][0]
    assert pick["trajectory"]
    data = {"id": uid, "pick": pick}
    series = agent.handle("trajectory", data)
    assert not series["truncated"]
    assert series["points"][0]["energy"] is None and series["points"][0]["fmax"] is None
    assert series["points"][1] == pytest.approx({"energy": -4, "fmax": 5, "volume": 64})
    geometry = agent.handle("structure", {**data, "frame": 1})
    assert geometry["initial"]["positions"][1][2] == pytest.approx(0.45)
    with pytest.raises(ValueError, match="End of trajectory"):
        agent.handle("structure", {**data, "frame": 2})
    monkeypatch.setattr(artifacts, "MAX_FRAMES", 1)
    assert agent.handle("trajectory", data) == {"truncated": True, "points": series["points"][:1]}


@pytest.mark.parametrize("result", [0, 1, None])
def test_node_checks_unversioned_runtime_without_loading_a_model(site, monkeypatch, result):
    from cryoxplorer.agent import probe, resources

    def run(args, **kwargs):
        assert args[:5] == [sys.executable, "-I", "-S", "-B", "-c"]
        assert "CDLL('libcudart.so')" in args[5]
        assert kwargs["timeout"] == 5
        if result is None:
            raise resources.subprocess.TimeoutExpired(args, 5)
        return SimpleNamespace(returncode=result)

    monkeypatch.delenv("SLURM_JOB_GPUS", raising=False)
    monkeypatch.setattr(resources.subprocess, "run", run)
    caps = probe.inspect_node({"workspace": str(site.workspace), "models": {}})
    assert caps["tools"]["libcudart.so"] is (result == 0)
    assert "symmetrix-xl" in caps["packages"]
    assert not site.workspace.exists()


def test_probe_uses_fixed_short_allocation(site, monkeypatch):
    from cryoxplorer.agent import probe

    def run(args, **kwargs):
        assert args[0] == "/bin/srun"
        assert {"--account=staff", "--time=00:01:00", "--cpus-per-task=1"} <= set(args)
        assert args[-2:] == ["-m", "cryoxplorer.agent.probe"]
        assert kwargs["timeout"] == 90
        return SimpleNamespace(returncode=0, stdout='{"node":"c01"}')

    monkeypatch.setattr(probe.shutil, "which", lambda _: "/bin/srun")
    monkeypatch.setattr(probe.subprocess, "run", run)
    agent = Agent(site)
    assert agent.handle("probe", {"slurm": {"account": "staff"}}) == {"node": "c01"}
    for params in ({"partition": "-p all"}, {"time_limit": "01:00:00"}, {"gres": "gpu:1;cmd"}):
        with pytest.raises(ValueError):
            agent.handle("probe", {"slurm": params})


def test_message_framing_and_incompatible_protocol(site):
    data = {"version": 1, "op": "list", "request_id": "r", "data": {}}
    src = io.BytesIO(b"[\n" + b"\n".join(json.dumps(x).encode() for x in [{**data, "version": 2}, data]))
    sink = io.BytesIO()
    assert serve(Agent(site), src, sink) == 0
    bad, old, ok = [json.loads(line) for line in sink.getvalue().splitlines()]
    assert "error" in bad and "Upgrade" in old["error"]
    assert ok == {"version": 1, "request_id": "r", "result": []}
    assert serve(Agent(site), io.BytesIO(b"x" * (MAX_MESSAGE + 1)), io.BytesIO()) == 1


def test_invalid_frames_do_not_crash_next_message(site):
    data = {"version": 1, "request_id": "ok", "op": "list", "data": {}}
    frames = [{**data, **d} for d in ({"version": True}, {"request_id": float("nan")}, {"op": []}, {})]
    sink = io.BytesIO()
    serve(Agent(site), io.BytesIO(b"\n".join(json.dumps(d).encode() for d in frames)), sink)
    responses = [json.loads(line) for line in sink.getvalue().splitlines()]
    assert all("error" in row for row in responses[:-1])
    assert responses[-1]["result"] == []


def test_restore_skips_broken_registration_and_rejects_named_pipe(site, result_store):
    agent = Agent(site)
    root = result_store()
    uid = _import(agent, root)
    broken = site.control(uuid4().hex)
    broken.mkdir()
    (broken / "entry.json").write_text("invalid")
    report = agent.handle("list", {"report": True})
    assert [entry["id"] for entry in report["entries"]] == [uid]
    assert report["skipped"] == [{"id": broken.name, "reason": "JSONDecodeError"}]
    record = json.loads((site.control(uid) / "events.jsonl").read_text())
    assert record["request_id"] == uid and record["level"] == "INFO" and record["module"] == "agent"
    fake = site.workspace / "fake"
    fake.mkdir()
    os.mkfifo(fake / "run.json")
    with pytest.raises(ValueError, match="regular"):
        _import(agent, fake)


@pytest.mark.parametrize("value", [None, "../../run", "a" * 33, "RUN" * 10, "a" * 31 + "\n"])
def test_identifier_is_not_a_path(value):
    with pytest.raises(ValueError):
        identifier(value)


def test_configuration_directories_and_resource_policies(site, tmp_path):
    config = tmp_path / "resources.json"
    config.write_text(json.dumps({"workspace": str(site.workspace), "slurm_only": True, "supervisor": "session"}))
    config.chmod(0o600)
    resources = Resources.load(config)
    assert resources.capabilities()["slurm_only"]
    with pytest.raises(ValueError, match="Slurm"):
        Agent(resources).handle("validate", _data())
    config.chmod(0o666)
    with pytest.raises(PermissionError):
        Resources.load(config)
    link = tmp_path / "alias"
    link.symlink_to(tmp_path)
    for path in (link, tmp_path.parent, tmp_path / "..", Path("relative")):
        with pytest.raises(ValueError):
            resources.check_path(path)
    with pytest.raises(ValueError):
        Agent(resources).handle("import", {"id": uuid4().hex, "path": str(tmp_path.parent)})


def test_preflight_has_no_side_effects_and_freezes_resources(site):
    agent = Agent(site)
    data = _data()
    data["settings"]["formulas"] = ["Si", "Si2", "NaCl"]
    preview = agent.handle("validate", data)
    assert preview["systems"] == ["NaCl", "Si"] and preview["attempts"] == 4
    assert preview["normalized"] == ["Si", "Si", "NaCl"]
    assert preview["seed"].startswith("#FORMULA=NaCl\n") and "Ge" not in preview["seed"]
    assert preview == agent.handle("validate", data)
    assert not site.workspace.exists()
    site.models["M"].write_bytes(b"replaced before submission")
    with pytest.raises(ValueError, match="expired"):
        agent.handle("create", {**data, "preview": preview["preview"]})
    assert not Path(preview["run_dir"]).exists()
    assert not Path(preview["output_dir"]).exists()
    assert planning.formula_report(["Si2", "invalid", "Na2Cl2", "Xx"]) == ["Si", None, "NaCl", None]


def test_model_alias_rechecked_at_submission(site):
    agent = Agent(site)
    data = _data()
    preview = agent.handle("validate", data)
    model = site.models["M"]
    moved = model.rename(model.with_suffix(".moved"))
    model.symlink_to(moved)
    with pytest.raises(ValueError, match="symbolic links"):
        agent.handle("create", {**data, "preview": preview["preview"]})
    assert not Path(preview["run_dir"]).exists()


def test_external_preflight_rejects_mismatched_adapter_before_allocation(tmp_path):
    # Use an isolated stdlib module to exercise the probe without a model or GPU.
    reference = tmp_path / "json.py"
    reference.write_bytes(Path(json.__file__).read_bytes())
    config = {"runtime": {"python": sys.executable}, "external_files": {"json.py": str(reference)}}
    spec = {"generator_config": config, "mode": "generate"}
    planning._check_adapters(spec)
    reference.write_text("# changed")
    with pytest.raises(ValueError, match="mismatched external adapter"):
        planning._check_adapters(spec)
    config["external_files"] = {"cryox_test_module_absent.py": str(reference)}
    with pytest.raises(ValueError, match="matching cryoxplorer-generators wheel"):
        planning._check_adapters(spec)
    planning._check_adapters({**spec, "mode": "replay"})


@pytest.mark.parametrize(
    "settings",
    [
        {"workers": -1},
        {"workers": True},
        {"formulas": ["../x"]},
        {"formulas": ["Si", ""]},
        {"slurm": {"activation_script": "arbitrary"}},
        {"slurm": {"partition": "normal;id"}},
        {"slurm": {"sbatch": "/bin/sh"}},
        {"options": {"num_structures": False}},
        {"relaxation": {"backend": "ase", "calculator": "custom"}},
        {"relaxation": {"backend": "symmetrix", "model": "/etc/passwd"}},
        {"relaxation": {"backend": "ase", "model": "M", "device": "cuda"}},
        {"relaxation": {"backend": "torch_sim", "model": "M", "batch_size": 2}},
        {"profile": "../etc"},
        {"ap_executable": "/usr/bin/id"},
        {"stage": "a" * 32},
    ],
)
def test_browser_cannot_supply_invalid_resources_or_commands(site, settings):
    data = _data()
    data["settings"].update(settings)
    with pytest.raises(ValueError):
        Agent(site).handle("validate", data)


def test_existing_run_is_read_only_and_rankable(site, result_store):
    agent = Agent(site)
    root = result_store()
    _commit(root)
    _commit(root, 2, "NONCONVERGED")
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    uid = _import(agent, root)
    assert Agent(site).handle("list", {})[0]["id"] == uid
    for op in ("stop", "resume"):
        with pytest.raises(PermissionError):
            agent.handle(op, {"id": uid, "request_id": uuid4().hex})
    rows = agent.handle("records", {"id": uid})["rows"]
    assert [r["status"] for r in rows] == ["CONVERGED", "NONCONVERGED"]
    assert rows[0]["enthalpy"] == -4.5
    geometry = agent.handle("structure", {"id": uid, "pick": rows[0]})
    assert geometry["relaxed"]["elements"] == ["Si", "Si"]
    assert geometry["initial"]["volume"] == pytest.approx(64)
    exported = agent.handle(
        "export", {"id": uid, "request_id": uuid4().hex, "items": rows, "formats": ["cell", "cif", "res"]}
    )
    assert set(exported[0]["files"]) == {"cell", "cif", "res"}
    assert agent.handle("compare", {"id": uid, "items": [rows[0]]}) == [0]
    with pytest.raises(ValueError, match="converged"):
        agent.handle("stage", {"id": uid, "items": rows})
    stage = agent.handle("stage", {"id": uid, "items": [rows[0]]})
    assert stage == agent.handle("stage", {"id": uid, "items": [rows[0]]})
    data = _data()
    del data["settings"]["seed"]
    data["settings"].update(replay=uid, stage=stage["stage"])
    preview = agent.handle("validate", data)
    assert preview["mode"] == "replay" and preview["attempts"] == 1
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    frozen = next((site.control(uid) / "stages").rglob("*.cell"))
    frozen.write_text("altered")
    with pytest.raises(ValueError, match="altered"):
        agent.handle("validate", data)
    del data["settings"]["stage"]
    assert agent.handle("validate", data)["attempts"] == 2
    output = Path(read_run(root)["spec"]["output_dir"])
    (output / "Si/generation/extra.cell").write_text("unrelated")
    with pytest.raises(ValueError, match="uncommitted"):
        agent.handle("validate", data)


def test_incremental_sparse_commits_and_paging(site, result_store, monkeypatch):
    agent = Agent(site)
    root = result_store()
    uid = _import(agent, root)
    monkeypatch.setattr(artifacts, "PAGE_SIZE", 1)
    directory = root / "Si"
    commit_candidate(directory, 2, "GENERATION_FAILED", metadata={"reason": "Generator timed out"})
    page = agent.handle("records", {"id": uid})
    assert page["cursor"]["Si"]["later"] == [2] and not page["more"]
    assert page["rows"][0]["reason"] == "Generator timed out"
    commit_candidate(directory, 1, "GENERATION_FAILED")
    commit_candidate(directory, 3, "GENERATION_FAILED")
    os.utime(directory / "records", ns=(1_000_000, 1_000_000))
    page = agent.handle("records", {"id": uid, "cursor": page["cursor"]})
    assert [r["attempt"] for r in page["rows"]] == [1] and page["more"]
    with monkeypatch.context() as patch:
        patch.setattr(artifacts, "_attempts", lambda *_: pytest.fail("Rescanned unchanged dense directory"))
        page = agent.handle("records", {"id": uid, "cursor": page["cursor"]})
    assert [r["attempt"] for r in page["rows"]] == [3] and not page["more"]
    assert page["cursor"]["Si"]["attempt"] == 3
    assert agent.handle("records", {"id": uid, "cursor": page["cursor"]})["rows"] == []
    commit_path(directory, 2).unlink()
    commit_candidate(directory, 4, "GENERATION_FAILED")
    os.utime(directory / "records", ns=(2_000_000, 2_000_000))
    with pytest.raises(ValueError, match="disappeared"):
        agent.handle("records", {"id": uid, "cursor": page["cursor"]})


def test_partial_submission_reports_missing_jobs_as_failed(site, tmp_path, monkeypatch):
    agent = Agent(site)
    rows = [{"status": "DONE", "job_id": "123_0"}, {"status": "PENDING"}]
    monkeypatch.setattr("cryoxplorer.agent.service.status", lambda *a, **kw: {"tasks": rows})
    entry = {"settings": {"slurm": {}}, "imported": False, "systems": ["Si", "Ge"]}
    uid = uuid4().hex
    assert agent._status(uid, tmp_path, entry, tmp_path)["status"] == "FAILED"
    rows[1]["job_id"] = "124_0"
    assert agent._status(uid, tmp_path, entry, tmp_path)["status"] == "PENDING"


def test_recent_commit_retries_visibility_then_export_rechecks_files(site, result_store):
    agent = Agent(site)
    root = result_store()
    row = _commit(root)
    uid = _import(agent, root)
    result = artifact_path(root / "Si", row["result_path"])
    hidden = result.rename(result.with_suffix(".hidden"))
    page = agent.handle("records", {"id": uid})
    assert page["retry"] and not page["rows"]
    hidden.rename(result)
    pick = agent.handle("records", {"id": uid, "cursor": page["cursor"]})["rows"][0]
    args = {"id": uid, "request_id": uuid4().hex, "formats": ["csv"], "items": [pick]}
    result.write_text("altered")
    with pytest.raises(ValueError, match="hash mismatch"):
        agent.handle("export", args)
    result.unlink()
    result.symlink_to(root / "Si-1.res")
    with pytest.raises(ValueError, match="symlink"):
        agent.handle("export", args)
    with pytest.raises(ValueError, match="changed since indexing"):
        agent.handle("structure", {"id": uid, "pick": {**pick, "checksum": "stale"}})


def test_log_tail_truncation_and_path_escape(site, result_store):
    agent = Agent(site)
    root = result_store()
    uid = _import(agent, root)
    directory = root / "Si"
    directory.mkdir()
    log = directory / "worker.log"
    log.write_text("开始\n")
    data = {"id": uid, "task": "Si", "kind": "worker"}
    first = agent.handle("logs", data)
    assert first["offset"] == len("开始\n".encode())
    log.write_text("开始\nOK\n")
    second = agent.handle("logs", {**data, "offset": first["offset"]})
    assert second["text"] == "OK\n"
    log.write_text("x")
    assert agent.handle("logs", {**data, "offset": second["offset"]})["reset"]
    log.unlink()
    log.symlink_to(root / "run.json")
    for change in ({}, {"task": ".."}, {"kind": "../run.json"}):
        with pytest.raises(ValueError):
            agent.handle("logs", {**data, **change})


def test_slurm_cancellation_requires_owner_name_script_and_stored_id(result_store, monkeypatch):
    root = result_store()
    name = "cryox-fixture"
    command = ["sbatch", f"--job-name={name}", str(root / "worker.sbatch"), str(root), "0"]
    write_json(root / "submissions/job.json", {"job_id": "42", "command": command})
    calls = []
    owner = os.getuid()
    line = f"42|{owner}|{name}|{root}/worker.sbatch"

    def run(argv):
        calls.append(argv)
        return SimpleNamespace(stdout=queue)

    monkeypatch.setattr(manager, "_run", run)
    for queue in (
        line.replace("42|", "43|"),
        line.replace(name, "unrelated"),
        line.replace(f"|{owner}|", f"|{owner + 1}|"),
        line + ".other",
    ):
        with pytest.raises((RuntimeError, PermissionError)):
            manager._stop_slurm(root)
    assert all(cmd[0] == "squeue" for cmd in calls)
    queue = line + "\n" + line.replace("42|", "43|")
    manager._stop_slurm(root)
    assert calls[-1][0] == "scancel" and calls[-1][-1] == "42" and "43" not in calls[-1]


def _wait_for(check, timeout=45):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if result := check():
            return result
        time.sleep(0.1)
    pytest.fail("Timed out waiting for supervised test worker")


def test_detached_stop_resume_and_idempotence(site, fake_ap, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "slow")
    agent = Agent(site)
    request = _data()
    uid = request["id"]
    request["preview"] = agent.handle("validate", request)["preview"]
    registered = agent.handle("create", request)
    assert agent.handle("create", request) == registered
    with pytest.raises(ValueError, match="different inputs"):
        agent.handle("create", {**request, "preview": "different"})
    root = Path(registered["run_dir"])
    try:
        agent = Agent(site)
        _wait_for(lambda: fake_ap[1].is_file())
        assert agent.handle("status", {"id": uid})["status"] == "RUNNING"
        stop = {"id": uid, "request_id": uuid4().hex}
        assert agent.handle("stop", stop) == agent.handle("stop", stop)
        _wait_for(lambda: not manager.alive(site.control(uid)))
        assert agent.handle("status", {"id": uid})["status"] == "STOPPED"
        stopped = agent.handle("usage", {"id": uid})
        assert len(stopped["items"]) == 1
        before = stopped["items"][0]["summary"]
        assert before["status"] == "STOPPED" and before["cpu_seconds"] > 0
        monkeypatch.setenv("FAKE_MODE", "good")
        resume = {"id": uid, "request_id": uuid4().hex}
        assert agent.handle("resume", resume) == agent.handle("resume", resume)
        _wait_for(lambda: not manager.alive(site.control(uid)))
        assert agent.handle("status", {"id": uid})["status"] == "DONE"
        history = Agent(site).handle("usage", {"id": uid})
        assert len(history["resumes"]) == 1
        assert {item["summary"]["status"] for item in history["items"]} == {"DONE", "STOPPED"}
        assert all(item["points"] and item["summary"]["end"] for item in history["items"])
        cursors = {item["summary"]["instance"]: item["cursor"] for item in history["items"]}
        assert before["instance"] in cursors
        assert not agent.handle("usage", {"id": uid, "cursor": cursors})["items"]
        summary = json.loads((site.control(uid) / "resources/summary.json").read_text())
        assert summary["cpu_seconds"] > before["cpu_seconds"]
        assert len(agent.handle("records", {"id": uid})["rows"]) == 2
        assert (root / "inputs/seed.cell").read_text() == request["settings"]["seed"]
    finally:
        if manager.alive(site.control(uid)):
            agent.handle("stop", {"id": uid, "request_id": uuid4().hex})
            _wait_for(lambda: not manager.alive(site.control(uid)))
