import json
import os
import signal
import subprocess
import sys
import time
import venv
from pathlib import Path

import pytest

from cryoxplorer import ap, records, workflow
from cryoxplorer.generation.registry import GENERATORS, GeneratorSpec


@pytest.fixture
def external_setup(tmp_path, monkeypatch, task_setup):
    environment = tmp_path / "independent-python"
    venv.EnvBuilder(with_pip=False, symlinks=True).create(environment)
    python = environment / "bin/python"
    probe = json.loads(
        subprocess.check_output(
            [
                str(python),
                "-I",
                "-c",
                "import sys,site,json,importlib.util; print(json.dumps({'prefix':sys.prefix,'site':site.getsitepackages()[0],"
                "'core':importlib.util.find_spec('cryoxplorer') is not None}))",
            ],
            text=True,
        )
    )
    assert probe["prefix"] == str(environment) and probe["core"] is False
    source = Path(__file__).resolve().parents[1] / "fixtures/generators/isolated_sampler.py"
    (Path(probe["site"]) / source.name).write_bytes(source.read_bytes())
    descriptor = GeneratorSpec(
        "candidates",
        "p2_fake_adapter",
        ("formula", "chemical_system", "unconditional", "property"),
        external_adapter="isolated_sampler",
        devices=("cpu", "cuda"),
    )
    monkeypatch.setitem(GENERATORS, "p2-fake", descriptor)
    calls, ready, child = [tmp_path / name for name in ("external-calls", "external-ready", "external-child")]
    for name, path in [("P3_CALLS", calls), ("P3_READY", ready), ("P3_CHILD", child)]:
        monkeypatch.setenv(name, str(path))
    create, _, resource, task_file = task_setup
    return create, python, calls, ready, child, resource, task_file


@pytest.mark.parametrize("relax", [False, True])
def test_real_independent_python_without_core_freezes_and_resumes(external_setup, fake_ap, relax):
    create, python, calls, _, _, _, _ = external_setup
    root = create(generate_only=not relax, runtime={"python": str(python), "omp_threads": 2, "mkl_threads": 1})
    result = workflow.run_task(root, "sample-001")
    assert result["status"] == "DONE" and result["attempted"] == 2
    rows = records.candidate_records(root / "sample-001")
    assert [r["composition"] for r in rows] == [{"Li": 2, "O": 1}, {"Li": 1, "O": 1}]
    assert [r["status"] for r in rows] == ["CONVERGED" if relax else "GENERATED"] * 2
    (event,) = map(json.loads, calls.read_text().splitlines())
    assert event["prefix"] == str(python.parent.parent) and event["core_available"] is False
    assert event["threads"] == "2" and event["device"] == "cpu" and event["visible"] == ""
    assert Path(event["path_python"]).parent == python.parent
    before = {p: p.read_bytes() for p in (root / "sample-001/records").glob("a*.json")}
    assert workflow.run_task(root, "sample-001")["status"] == "DONE"
    assert len(calls.read_text().splitlines()) == 1 and all(p.read_bytes() == data for p, data in before.items())
    if not relax:
        assert not fake_ap[1].exists()


def test_same_protocol_default_and_external(external_setup):
    create, python, _, _, _, _, _ = external_setup
    roots = [create(), create(runtime={"python": str(python)})]
    result_rows = []
    for root in roots:
        assert workflow.run_task(root, "sample-001")["status"] == "DONE"
        result_rows.append(records.candidate_records(root / "sample-001"))
    assert [[(r["candidate_id"], r["composition"], r["status"]) for r in rows] for rows in result_rows][0] == [
        (r["candidate_id"], r["composition"], r["status"]) for r in result_rows[1]
    ]


@pytest.mark.parametrize(
    "mode,reason",
    [
        ("missing", "environment_error"),
        ("fail", "generation_exit_1"),
        ("slow", "generation_timeout"),
        ("ignore", "generation_timeout"),
    ],
)
def test_external_failures_and_timeout_reap(external_setup, monkeypatch, mode, reason):
    create, python, calls, ready, child, _, _ = external_setup
    monkeypatch.setenv("P3_MODE", mode)
    root = create(runtime={"python": str(python), "timeout": 0.5})
    result = workflow.run_task(root, "sample-001")
    assert result["status"] == "FAILED" and reason in result["reason"] and result["attempted"] == 0
    event = json.loads(calls.read_text().splitlines()[0])
    with pytest.raises(ProcessLookupError):
        os.kill(event["pid"], 0)
    assert not (root / "sample-001/.prepared").exists()
    log = (root / "sample-001/generation.log").read_text()
    if mode == "missing":
        assert "ModuleNotFoundError" in log


def test_normal_leader_exit_does_not_leave_orphan(external_setup, monkeypatch):
    create, python, _, _, child, _, _ = external_setup
    monkeypatch.setenv("P3_MODE", "orphan")
    root = create(runtime={"python": str(python)})
    pid = None
    try:
        assert workflow.run_task(root, "sample-001")["status"] == "DONE"
        pid = int(child.read_text())
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)
    finally:
        if pid is not None:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def test_outer_cancel_saves_stopped_and_reaps_external_tree(external_setup, monkeypatch):
    create, python, calls, ready, child, _, _ = external_setup
    monkeypatch.setenv("P3_MODE", "tree")
    root = create(runtime={"python": str(python)})
    process = subprocess.Popen(
        [sys.executable, "-B", "-m", "cryoxplorer", "resume", str(root), "--no-progress"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 15
        while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert ready.exists()
        process.send_signal(signal.SIGTERM)
        output, _ = process.communicate(timeout=15)
        assert process.returncode == 130, output
        assert records.cached_progress(root / "sample-001")["status"] == "STOPPED"
        saved = json.loads((root / "local-execution.json").read_text())
        assert saved["results"][0]["returncode"] == 130
        for pid in [int(ready.read_text()), int(child.read_text())]:
            with pytest.raises(ProcessLookupError):
                os.kill(pid, 0)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        for marker in [ready, child]:
            if marker.exists():
                try:
                    os.kill(int(marker.read_text()), signal.SIGKILL)
                except ProcessLookupError:
                    pass
    monkeypatch.setenv("P3_MODE", "good")
    assert workflow.run_task(root, "sample-001")["status"] == "DONE"


def test_interpreter_and_resource_changes_reject_resume(external_setup):
    create, python, calls, _, _, resource, _ = external_setup
    root = create(runtime={"python": str(python)})
    assert workflow.run_task(root, "sample-001")["status"] == "DONE"
    resource.write_text("changed after freeze")
    assert workflow.run_task(root, "sample-001")["status"] == "FAILED"
    assert len(calls.read_text().splitlines()) == 1


def test_python_missing_or_unsupported_is_rejected(task_setup, tmp_path):
    create, _, _, _ = task_setup
    with pytest.raises(ValueError, match="Python"):
        create(runtime={"python": str(tmp_path / "missing")})
    with pytest.raises(ValueError, match="external Adapter"):
        create(runtime={"python": sys.executable})


@pytest.mark.parametrize(
    "generation_device,relax_device", [("cpu", "cpu"), ("cuda", "cpu"), ("cpu", "cuda"), ("cuda", "cuda")]
)
def test_stage_resources_are_passed_in_sequential_fake_execution(
    external_setup, fake_ap, tmp_path, monkeypatch, generation_device, relax_device
):
    from cryoxplorer.relaxation.config import RelaxationConfig

    create, python, calls, _, _, _, _ = external_setup
    probe = tmp_path / "nvidia-smi"
    probe.write_text("#!/bin/sh\nprintf '0, GPU-fake\\n'\n")
    probe.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0")
    model = tmp_path / "fake.model"
    model.write_text("fake only, never loaded")
    config = RelaxationConfig("torch_sim", "torch-sim:mace:" + str(model), device=relax_device)
    root = create(
        generate_only=False,
        relaxation_config=config,
        runtime={"python": str(python), "device": generation_device, "omp_threads": 2},
    )
    assert workflow.run_task(root, "sample-001")["converged"] == 2
    (event,) = map(json.loads, calls.read_text().splitlines())
    assert event["device"] == generation_device
    assert event["visible"] == ("0" if generation_device == "cuda" else "")
    relaxation = records.formula_paths(root / "sample-001")[1]
    starts = [
        json.loads(line) for line in (relaxation / "ap.log").read_text().splitlines() if '"event": "ap_start"' in line
    ]
    assert starts and all(row["environment"]["CUDA_VISIBLE_DEVICES"] == "0" for row in starts)
    assert all(row["command"][row["command"].index("--device") + 1] == relax_device for row in starts)
    assert all(row["environment"]["OMP_NUM_THREADS"] == "1" for row in starts)


def test_external_startup_failure_is_classified_and_resumable(external_setup, monkeypatch):
    create, python, _, _, _, _, _ = external_setup
    root = create(runtime={"python": str(python)})
    original = ap.subprocess.Popen

    def start(argv, *args, **kwargs):
        if argv[0] == str(python) and "bridge.py" in argv[2]:
            raise OSError("injected external startup failure")
        return original(argv, *args, **kwargs)

    monkeypatch.setattr(ap.subprocess, "Popen", start)
    result = workflow.run_task(root, "sample-001")
    assert result["status"] == "FAILED" and result["reason"] == "generation_startup_error"
    monkeypatch.setattr(ap.subprocess, "Popen", original)
    assert workflow.run_task(root, "sample-001")["status"] == "DONE"


def test_changed_python_and_frozen_cell_are_not_regenerated(external_setup):
    create, python, calls, _, _, _, _ = external_setup
    root = create(runtime={"python": str(python)})
    assert workflow.run_task(root, "sample-001")["status"] == "DONE"
    directory = root / "sample-001/.prepared"
    first = next((directory / "candidates").glob("*.cell"))
    original = first.read_bytes()
    first.write_text("corrupted frozen structure")
    assert workflow.run_task(root, "sample-001")["status"] == "FAILED"
    first.write_bytes(original)
    # Remove only the disposable venv symlink, never mutate its base Python executable.
    assert python.is_symlink()
    python.unlink()
    python.write_text("changed disposable interpreter")
    python.chmod(0o755)
    result = workflow.run_task(root, "sample-001")
    assert result["status"] == "FAILED" and "Python or bridge changed" in result["reason"]
    assert len(calls.read_text().splitlines()) == 1


def test_executable_that_is_not_python_is_rejected(external_setup, tmp_path):
    create, _, _, _, _, _, _ = external_setup
    path = tmp_path / "not-python"
    path.write_text("#!/bin/sh\nexit 7\n")
    path.chmod(0o755)
    with pytest.raises(ValueError, match="Cannot execute Generator Python"):
        create(runtime={"python": str(path)})


def test_external_manifest_paths_are_verified(external_setup, monkeypatch):
    create, python, _, _, _, _, _ = external_setup
    root = create(runtime={"python": str(python)})
    # Invoke the normal child command, then corrupt only its temporary response before the Core finalizer.
    original = ap.execute

    def execute(record, work, operation, *args, **kwargs):
        if operation == "finalize":
            response = work / "bridge-result.json"
            data = json.loads(response.read_text())
            data["cells"] = ["../outside.cell"]
            records.write_json(response, data)
        return original(record, work, operation, *args, **kwargs)

    monkeypatch.setattr(ap, "execute", execute)
    result = workflow.run_task(root, "sample-001")
    assert result["status"] == "FAILED" and not records.candidate_records(root / "sample-001")
    assert "Unsafe external candidate path" in (root / "sample-001/generation.log").read_text()


def test_local_slot_bounds_external_generation_cpu_affinity(external_setup):
    from cryoxplorer.execution import execute_local

    create, python, calls, _, _, _, _ = external_setup
    allowed = os.sched_getaffinity(0)
    threads = min(2, len(allowed))
    root = create(runtime={"python": str(python), "omp_threads": threads})
    assert execute_local(root, 1, no_progress=True)
    (event,) = map(json.loads, calls.read_text().splitlines())
    assert len(event["cpus"]) == threads and set(event["cpus"]).issubset(allowed)
    assert event["threads"] == str(threads)


def test_core_finalizer_is_cancellable_under_the_same_supervisor(external_setup, monkeypatch, tmp_path):
    create, python, calls, _, _, _, task_file = external_setup
    marker = tmp_path / "core-finalizer-ready"
    hook = task_file.parent / "hooks/sitecustomize.py"
    with hook.open("a") as stream:
        stream.write(
            "\nimport os\nif os.environ.get('P3_HOLD_FINALIZER'):\n"
            "    import cryoxplorer.generation.runtime as rt, time\n"
            "    from pathlib import Path\n"
            "    original_finish = rt.finish_external\n"
            "    def held(*args, **kwargs):\n"
            "        Path(os.environ['P3_FINALIZER_READY']).write_text(str(os.getpid()))\n"
            "        time.sleep(3600)\n"
            "        return original_finish(*args, **kwargs)\n"
            "    rt.finish_external = held\n"
        )
    monkeypatch.setenv("P3_HOLD_FINALIZER", "1")
    monkeypatch.setenv("P3_FINALIZER_READY", str(marker))
    root = create(runtime={"python": str(python)})
    process = subprocess.Popen(
        [sys.executable, "-B", "-m", "cryoxplorer", "resume", str(root), "--no-progress"],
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
        assert records.cached_progress(root / "sample-001")["status"] == "STOPPED"
        with pytest.raises(ProcessLookupError):
            os.kill(int(marker.read_text()), 0)
        assert not records.candidate_records(root / "sample-001")
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    monkeypatch.delenv("P3_HOLD_FINALIZER")
    assert workflow.run_task(root, "sample-001")["status"] == "DONE"
