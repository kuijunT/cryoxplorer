"""Regression tests for bounded automatic search and allocation boundaries."""

import json
import time

import pytest

from cryoxplorer import ap
from cryoxplorer.store import candidate_records, read_run
from cryoxplorer.workflow import run_formula


def test_allocation_end_is_not_a_candidate_failure(make_run, fake_ap, monkeypatch):
    root = make_run(target=None, max_attempts=2)
    monkeypatch.setenv("SLURM_JOB_ID", "101")
    monkeypatch.setenv("SLURM_JOB_END_TIME", str(int(time.time()) + 15))
    result = run_formula(root, "Si")
    assert (result["status"], result["reason"], result["attempted"]) == ("STOPPED", "slurm_time", 0)
    assert not fake_ap[1].exists()
    monkeypatch.setenv("SLURM_JOB_END_TIME", str(int(time.time()) + 250))
    assert run_formula(root, "Si")["converged"] == 2


@pytest.mark.parametrize("seconds", [299, 300, 301])
def test_search_and_replay_share_worker_deadline(make_run, monkeypatch, seconds):
    root = make_run(target=None, max_attempts=1)
    monkeypatch.setenv("SLURM_JOB_ID", "101")
    monkeypatch.setenv("SLURM_JOB_END_TIME", str(int(time.time()) + seconds))
    work = root / "Si/.work"
    work.mkdir(parents=True)
    (work / "batch.json").write_text(json.dumps({"formula": "Si"}))
    for operation in ("search", "relax"):
        argv = ap.command(read_run(root), work, operation, 1)
        assert argv[argv.index("--walltime-buffer") + 1] == "0"


def test_short_allocation_preserves_uncommitted_inputs(make_run, monkeypatch, fake_ap):
    root = make_run(target=None, max_attempts=1)
    monkeypatch.setenv("SLURM_JOB_ID", "102")
    monkeypatch.setenv("SLURM_JOB_END_TIME", str(int(time.time()) + 67))
    monkeypatch.setenv("FAKE_MODE", "slow")
    result = run_formula(root, "Si")
    assert result["status"] == "STOPPED"
    assert not candidate_records(root / "Si")
    monkeypatch.setenv("SLURM_JOB_END_TIME", str(int(time.time()) + 299))
    monkeypatch.delenv("FAKE_MODE")
    assert run_formula(root, "Si")["converged"] == 1
    assert len(candidate_records(root / "Si")) == 1


def auto(cpu=1, **kwargs):
    from cryoxplorer.optimization.planning import Automatic

    return Automatic(cpu, **kwargs)


def test_first_worker_and_gap_recovery(make_run, fake_ap, monkeypatch):
    from threading import Event

    from cryoxplorer.workflow.loop import run_unit

    monkeypatch.setattr("cryoxplorer.optimization.planning.local_limits", lambda: (3, 12 << 30))
    root = make_run(target=None, max_attempts=10, optimization=auto(3))
    plan = read_run(root)["spec"]["optimization"]
    assert [u["end"] - u["start"] + 1 for u in plan["units"]] == [4, 3, 3]
    for index in (2, 0, 1):
        run_unit(root, index, Event())
    progress = json.loads((root / "Si/progress.json").read_text())
    assert progress["status"] == "DONE"
    assert progress["converged"] == 10
    assert progress["performance"]["first"]["attempt"] == 8
    assert [row["attempt"] for row in candidate_records(root / "Si")] == list(range(1, 11))
    calls = [json.loads(x) for x in fake_ap[1].read_text().splitlines()]
    assert calls[0]["attempts"] == [8]
    assert calls[2]["attempts"] == [1, 2, 3, 4]
    assert run_unit(root, 0, Event())["status"] == "DONE"
    assert len(fake_ap[1].read_text().splitlines()) == len(calls)


def test_no_convergence_does_not_lock_small_batches(make_run, fake_ap, monkeypatch):
    from threading import Event

    from cryoxplorer.workflow.loop import run_unit

    monkeypatch.setenv("FAKE_MODE", "never")
    root = make_run(target=None, max_attempts=9, optimization=auto())
    run_unit(root, 0, Event())
    calls = [json.loads(x) for x in fake_ap[1].read_text().splitlines()]
    assert [len(x["attempts"]) for x in calls[:4]] == [1, 1, 1, 2]
    assert not (root / ".first.json").exists()


def test_validated_cached_model_and_corruption(tmp_path, monkeypatch):
    from cryoxplorer.optimization.cache import model_snapshot

    monkeypatch.setenv("CRYOX_CACHE_DIR", str(tmp_path / "shared"))
    calls = []

    def convert(target):
        calls.append(target)
        path = target / "test.json"
        path.write_text('{"r_cut": 6, "num_elements": 1, "atomic_numbers":[14]}')
        return path

    key = {"species": [14], "checkpoint": "v1"}
    file, state, _ = model_snapshot(key, tmp_path, convert)
    assert state == "built"
    assert model_snapshot(key, tmp_path, convert)[:2] == (file, "hit")
    assert len(calls) == 1
    assert model_snapshot({**key, "checkpoint": "v2"}, tmp_path, convert)[1] == "built"
    file.write_text("bad")
    assert model_snapshot(key, tmp_path, convert)[1] == "private"
    file.unlink()
    file.symlink_to(tmp_path / "untouched")
    assert model_snapshot(key, tmp_path, convert)[1] == "private"
    assert not (tmp_path / "untouched").exists()


def test_simultaneous_workers_share_one_formula(make_run, fake_ap):
    from cryoxplorer.execution import execute_local
    from cryoxplorer.store import cached_progress

    root = make_run(target=None, max_attempts=14, optimization=auto(2))
    assert execute_local(root, no_progress=True)
    calls = [json.loads(line) for line in fake_ap[1].read_text().splitlines()]
    assert len({tuple(row["cpus"]) for row in calls}) == 2
    assert sorted(n for row in calls for n in row["attempts"]) == list(range(1, 15))
    row = cached_progress(root / "Si")
    assert row["attempted"] == row["converged"] == 14
    assert row["status"] == "DONE"
    assert row["performance"]["active"] == 0
    assert len(candidate_records(root / "Si")) == 14
    assert execute_local(root)
    assert len(fake_ap[1].read_text().splitlines()) == len(calls)


def test_slurm_array_aggregation_and_targeted_recovery(make_run, monkeypatch):
    import os
    import subprocess

    import cryoxplorer.slurm.execution as scheduler
    import cryoxplorer.slurm.status as query
    from cryoxplorer.agent.accounting import submissions
    from cryoxplorer.slurm.scheduler import SchedulerQuery

    root = make_run(target=None, max_attempts=5, optimization=auto(2, slurm=True))
    monkeypatch.setattr(scheduler, "submit_job", lambda command: "101")
    monkeypatch.setattr(query, "query_jobs", lambda *args: SchedulerQuery({"101_0": "FAILED", "101_1": "COMPLETED"}))
    commands = scheduler.submit(root)
    assert "--array=0-1%2" in commands[0] and "--cpus-per-task=1" in commands[0]
    job_id = read_run(root)["run_id"]
    assert submissions(root, job_id) == {"101_0": 0, "101_1": 0}
    for part in (1, 0):
        result = subprocess.run(
            ["bash", str(root / "worker.sbatch"), str(root), "0"],
            env={
                **os.environ,
                "SLURM_ARRAY_JOB_ID": "101",
                "SLURM_ARRAY_TASK_ID": str(part),
                "SLURM_CPUS_PER_TASK": "1",
            },
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        if part == 1:
            resume = scheduler.submit(root, dry_run=True)
            assert len(resume) == 1 and "--array=0%1" in resume[0]
    rows = query.status(root)["tasks"]
    assert len(rows) == 1 and rows[0]["converged"] == 5 and rows[0]["status"] == "DONE"
    assert scheduler.submit(root, dry_run=True) == []


def test_variable_slurm_memory_and_thread_caps(make_run, monkeypatch):
    from types import SimpleNamespace

    import cryoxplorer.slurm.execution as scheduler

    monkeypatch.setattr(scheduler.shutil, "which", lambda cmd: cmd)
    monkeypatch.setattr(
        scheduler, "_run", lambda args: SimpleNamespace(stdout="PartitionName=example Default=YES MaxMemPerCPU=3880")
    )
    options = scheduler.SlurmOptions(memory="12G")
    assert scheduler.allocation_floor(options, 1 << 30) == 4
    options = scheduler.SlurmOptions(memory="5G")
    floor = scheduler.allocation_floor(options, 1 << 30)
    assert floor == 2
    root = make_run(
        target=None,
        max_attempts=8,
        formulas=["Ge", "Si", "C", "Li"],
        optimization=auto(6, slurm=True, min_cpus=floor, recommendations={"Si": {"threads": 4}}),
    )
    commands = scheduler.submit(root, options=options, dry_run=True)
    assert len(commands) == 2
    assert "--array=0-2%3" in commands[0] and "--cpus-per-task=2" in commands[0]
    assert "--array=3%1" in commands[1] and "--cpus-per-task=4" in commands[1]
    assert "--dependency=afterany:PREVIOUS_JOB" in commands[1]


def test_typed_gpu_array_has_one_card_per_shard(tmp_path, fake_ap, monkeypatch):
    monkeypatch.setattr("cryoxplorer.slurm.execution.allocation_floor", lambda *args: 1)
    from cryoxplorer.relaxation.config import get_relaxation_config
    from cryoxplorer.slurm.execution import SlurmOptions, submit
    from cryoxplorer.workflow import RunOptions, prepare_run

    model = tmp_path / "model"
    model.write_bytes(b"model")
    monkeypatch.delenv("CRYOX_EXPERIMENTAL_MULTI_GPU", raising=False)
    with pytest.raises(ValueError, match="awaiting verification"):
        prepare_run(
            tmp_path / "blocked",
            get_relaxation_config("symmetrix", model=model, device="cuda"),
            RunOptions(13),
            formulas=["Si"],
            output_dir=tmp_path / "out",
            ap_executable=str(fake_ap[0]),
            optimization=auto(4, slurm=True, gpu_budget=2, gpu_type="5090"),
        )
    assert not (tmp_path / "blocked").exists()
    monkeypatch.setenv("CRYOX_EXPERIMENTAL_MULTI_GPU", "1")
    root = prepare_run(
        tmp_path / "gpu",
        get_relaxation_config("symmetrix", model=model, device="cuda"),
        RunOptions(13),
        formulas=["Si"],
        output_dir=tmp_path / "out",
        ap_executable=str(fake_ap[0]),
        optimization=auto(4, slurm=True, gpu_budget=2, gpu_type="5090"),
    )
    commands = submit(root, options=SlurmOptions(gres="gpu:5090:1"), dry_run=True)
    assert "--array=0-1%2" in commands[0] and "--gres=gpu:5090:1" in commands[0]
    for bad in ("gpu:2", "gpu:4090:1", "gpu:5090:2"):
        with pytest.raises(ValueError, match="GPU"):
            submit(root, options=SlurmOptions(gres=bad), dry_run=True)


def test_concurrent_conversions_and_disk_full(tmp_path, monkeypatch):
    import errno
    from concurrent.futures import ThreadPoolExecutor

    from cryoxplorer.optimization import cache

    monkeypatch.setenv("CRYOX_CACHE_DIR", str(tmp_path / "user"))
    calls = []
    identity = dict(species=[14], checkpoint="sha")

    def convert(folder):
        calls.append(folder)
        time.sleep(0.025)
        model = folder / "model.json"
        model.write_text('{"r_cut": 5, "num_elements": 1, "atomic_numbers":[14]}')
        return model

    with ThreadPoolExecutor(4) as workers:
        outcomes = list(workers.map(lambda n: cache.model_snapshot(identity, tmp_path / str(n), convert), range(4)))
    assert len(calls) == 1
    assert sorted(r[1] for r in outcomes) == ["built", "hit", "hit", "hit"]
    assert all((r[0].stat().st_mode & 0o077) == 0 for r in outcomes)

    def full(*args):
        raise OSError(errno.ENOSPC, "disk full")

    monkeypatch.setattr(cache, "atomic_bytes", full)
    private, status, reason = cache.model_snapshot({**identity, "checkpoint": "other"}, tmp_path / "4", convert)
    assert status == "private" and reason == "invalid_or_unwritable" and private.is_file()
    with pytest.raises(OSError, match="disk full"):
        cache.model_snapshot({**identity, "checkpoint": "third"}, tmp_path / "5", full)


def test_replay_timeout_only_consumes_started_candidate(make_run, monkeypatch):
    from cryoxplorer.store import write_json

    generated = make_run(target=None, max_attempts=4, generate_only=True)
    run_formula(generated, "Si")
    root = make_run(target=None, max_attempts=4, chunk=4, input_candidates=generated)
    execute = ap.execute
    sizes = []

    def interrupt_once(record, work, operation, size, *args, **kwargs):
        sizes.append(size)
        if len(sizes) > 1:
            return execute(record, work, operation, size, *args, **kwargs)
        outcome = dict(returncode=-15, reason="candidate_timeout", interrupted=False, elapsed_seconds=1, cpu_seconds=1)
        write_json(work / "exit.json", outcome)
        return outcome

    monkeypatch.setattr(ap, "execute", interrupt_once)
    result = run_formula(root, "Si")
    assert result["attempted"] == 4
    assert result["failed"] == 1
    assert sizes == [4, 3]
    assert [r["status"] for r in candidate_records(root / "Si")] == ["INVALID"] + ["CONVERGED"] * 3


def test_untrusted_recovery_paths_and_duplicate_manager(make_run):
    from threading import Event

    from cryoxplorer.execution import execute_local
    from cryoxplorer.locking import file_lock
    from cryoxplorer.store import write_json
    from cryoxplorer.workflow.loop import run_unit

    root = make_run(target=None, max_attempts=4, optimization=auto(1))
    with file_lock(root / ".locks/automatic-manager.lock"), pytest.raises(RuntimeError, match="任务锁"):
        execute_local(root)
    work = root / "Si/.work-0"
    work.mkdir(parents=True)
    entries = [dict(attempt=1, native="../outside", raw="../outside.cell", input_sha256="")]
    write_json(work / "batch.json", dict(formula="Si", start=1, size=1, entries=entries, operation="relax"))
    assert "identity" in run_unit(root, 0, Event())["reason"]
    assert not candidate_records(root / "Si")


def test_true_holes_are_reconciled_and_verified(make_run, fake_ap):
    from threading import Event

    from cryoxplorer.store import artifact_path, commit_path
    from cryoxplorer.workflow.loop import run_unit

    root = make_run(target=None, max_attempts=7, optimization=auto(1))
    assert run_unit(root, 0, Event())["status"] == "DONE"
    # A real gap has neither a published record nor previously owned output files.
    for n in (2, 4):
        path = commit_path(root / "Si", n)
        item = json.loads(path.read_text())
        for key, value in item.items():
            if key.endswith("_path"):
                artifact_path(root / "Si", value).unlink()
        path.unlink()
    fake_ap[1].write_text("")
    result = run_unit(root, 0, Event())
    assert result["status"] == "DONE"
    assert [json.loads(line)["attempts"] for line in fake_ap[1].read_text().splitlines()] == [[2], [4]]
    assert len(candidate_records(root / "Si")) == 7


def test_conservative_gpu_lease_and_model_match(tmp_path, monkeypatch):
    from cryoxplorer.agent import node
    from cryoxplorer.optimization.runtime import verify_allocation

    plan = dict(slurm=True, gpu_budget=2, gpu_type="5090", memory_per_worker=1 << 30, min_cpus=1)
    monkeypatch.setattr("os.sched_setaffinity", lambda *args: None)
    monkeypatch.setenv("SLURM_ARRAY_JOB_ID", "40")
    monkeypatch.setenv("SLURM_CPUS_PER_TASK", "1")
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0,1")
    devices = [{"name": "NVIDIA GeForce RTX 5090"}]
    monkeypatch.setattr(node, "_gpus", lambda: (devices, None))
    with pytest.raises(ValueError, match="one visible"):
        verify_allocation(tmp_path, plan, {"threads": 1})
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "1")
    verify_allocation(tmp_path, plan, {"threads": 1})
    devices[0]["name"] = "RTX 4090"
    with pytest.raises(ValueError, match="GPU type"):
        verify_allocation(tmp_path, plan, {"threads": 1})
    monkeypatch.setenv("SLURM_CPUS_PER_TASK", "4")
    with pytest.raises(ValueError, match="matching Slurm"):
        verify_allocation(tmp_path, plan, {"threads": 1})


def test_shard_elapsed_and_dynamic_batches():
    from cryoxplorer.optimization.runtime import intervals_union, next_chunk

    assert intervals_union([[3, 9], [1, 5], [12, 15], [4, 6]]) == [[1, 9], [12, 15]]
    assert next_chunk(5, 5, 0, "") == 10
    assert next_chunk(5, 33, 0, "") == 5
    assert next_chunk(5, 66, 0, "") == 2
    assert next_chunk(5, 30, 3, "") == 2
    assert next_chunk(2, 2, 0, "candidate_timeout") == 1
    with pytest.raises(ValueError):
        intervals_union([[10, 3]])


def test_automatic_sparse_page_resume_and_gap(make_run, fake_ap, monkeypatch):
    from threading import Event

    from cryoxplorer.agent import artifacts
    from cryoxplorer.workflow.loop import run_unit

    monkeypatch.setattr("cryoxplorer.optimization.planning.local_limits", lambda: (3, 12 << 30))
    root = make_run(target=None, max_attempts=11, optimization=auto(3))
    run = read_run(root)
    monkeypatch.setattr(artifacts, "PAGE_SIZE", 2)
    seen = []
    cursor = {}
    for part in (2, 0, 1):
        run_unit(root, part, Event())
        for _ in range(10):
            page = artifacts.records(root, run, cursor)
            seen.extend(row["attempt"] for row in page["rows"])
            cursor = json.loads(json.dumps(page["cursor"]))
            if not page["more"]:
                break
    assert seen[0] == 9 and sorted(seen) == list(range(1, 12))
    assert cursor["Si"]["attempt"] == 11
    assert not artifacts.records(root, run, cursor)["rows"]
    for invalid in ([[0, 3]], [[1, 12]], [[1, 4], [2, 5]]):
        with pytest.raises(ValueError):
            list(artifacts._expand(invalid, 11))


def test_orphaned_artifact_must_not_be_overwritten(make_run):
    from threading import Event

    from cryoxplorer.store import artifact_path, commit_path
    from cryoxplorer.workflow.loop import run_unit

    root = make_run(target=None, max_attempts=3, optimization=auto(1))
    run_unit(root, 0, Event())
    orphan = commit_path(root / "Si", 2)
    saved = artifact_path(root / "Si", json.loads(orphan.read_text())["input_path"])
    expected = saved.read_bytes()
    orphan.unlink()
    outcome = run_unit(root, 0, Event())
    assert outcome["status"] == "FAILED" and "overwrite" in outcome["reason"]
    assert saved.read_bytes() == expected and not orphan.exists()


def test_first_threads_fit_lease_then_revert(make_run, monkeypatch):
    from cryoxplorer.execution import execute_local
    from cryoxplorer.optimization import planning

    monkeypatch.setattr(planning, "local_limits", lambda: (4, 3 << 30))
    options = auto(2, recommendations={"Si": {"threads": 1, "fastest": 2}})
    root = make_run(target=None, max_attempts=7, optimization=options)
    assert execute_local(root, no_progress=True)
    events = [json.loads(s) for s in (root / "Si/parts/0/performance.jsonl").read_text().splitlines()]
    assert [e["threads"] for e in events] == [2, 1, 1]
    assert [e["size"] for e in events] == [1, 5, 1]


def test_sparse_interval_validation_and_large_prefix():
    from cryoxplorer.agent.artifacts import _acknowledged, _expand
    from cryoxplorer.optimization.planning import split_attempts

    spans = split_attempts(100000, 31)
    assert spans[-1][-1] == 100000
    numbers = {i for lo, hi in reversed(spans) for i in range(lo, hi + 1)}
    assert numbers == set(range(1, 100001))
    cursor = _acknowledged(0, numbers - {1, 4})
    assert cursor["ranges"] == [[2, 3], [5, 100000]]
    assert set(_expand(cursor["ranges"], 100000)) == numbers - {1, 4}


def test_cli_preview_is_free_and_manual_controls_are_exclusive(tmp_path, fake_ap, capsys):
    from cryoxplorer import cli

    seed = tmp_path / "seed.cell"
    seed.write_text("#VARVOL=20\n")
    model = tmp_path / "model"
    model.write_bytes(b"weights")
    root = tmp_path / "run"
    args = [
        "run",
        "--formula",
        "Si",
        "--num-structures",
        "4",
        "--run-dir",
        str(root),
        "--output-dir",
        str(tmp_path / "structures"),
        "--seed-cell",
        str(seed),
        "--backend",
        "symmetrix",
        "--model",
        str(model),
        "--ap-executable",
        str(fake_ap[0]),
        "--cpu-budget",
        "2",
    ]
    controls = [*args, "--auto-optimize"]
    assert cli.main([*controls, "--calibrate", "--calibration-time", "60", "--dry-run"]) == 0
    assert "Preview only" in capsys.readouterr().out
    assert not (tmp_path / ".cryoxplorer").exists() and not root.exists() and not fake_ap[1].exists()
    for options in (
        args,
        [*controls, "--chunk-size", "5"],
        [*controls, "--workers", "1"],
        [*controls, "--calibration-time", "1"],
        [*controls, "--omp-threads", "2"],
    ):
        with pytest.raises(SystemExit) as failure:
            cli.main(options)
        assert failure.value.code == 2
    assert cli.main([*controls, "--no-progress"]) == 0
    assert len(read_run(root)["spec"]["optimization"]["units"]) == 2
    assert cli.main(["resume", str(root), "--work=1", "--no-progress"]) == 1
    assert "Cannot override" in capsys.readouterr().err
    assert cli.main(["resume", str(root), "--no-progress"]) == 0
    assert len(candidate_records(root / "Si")) == 4


def test_steady_throughput_uses_true_overlap():
    from cryoxplorer.optimization.runtime import _combine

    def snapshot(end):
        recent = [
            dict(priority=True, seconds=3, attempted=1, converged=1, end=end - 10),
            dict(seconds=10, attempted=2, converged=2, end=end),
        ]
        return {"status": "DONE", "recent": recent, "statuses": {"CONVERGED": 3}, "intervals": [[end - 13, end]]}

    serial = _combine([snapshot(20), snapshot(40)], 6, None)[0]
    parallel = _combine([snapshot(20), snapshot(20)], 6, None)[0]
    assert serial["performance"]["steady_samples"] == 4
    assert serial["wall_seconds"] == 26
    assert serial["performance"]["steady_hour"] == 720
    assert parallel["wall_seconds"] == 13
    assert parallel["performance"]["steady_hour"] == 1440


def test_missed_deadline_starts_no_new_batch_and_rss_reduces_size(make_run):
    from cryoxplorer.optimization.runtime import Shard

    root = make_run(target=None, max_attempts=10, optimization=auto(1))
    record = read_run(root)
    shard = Shard(root / "Si", record, record["spec"]["optimization"]["units"][0])
    shard.leader = False
    shard.recent = [{"attempted": 5, "seconds": 50, "converged": 5}]
    assert shard.batch(1) == (1, 0)
    assert shard.batch(21) == (1, 2)
    shard.statuses = {i: "CONVERGED" for i in range(1, 6)}
    shard.observe(
        dict(elapsed_seconds=12, peak_rss_mb=2310, returncode=0, reason="", interrupted=False),
        {"start": 1, "size": 5},
        0,
    )
    assert shard.chunk == 2
    assert json.loads((shard.part / "performance.jsonl").read_text())["decision"] == "memory_pressure"


def test_concurrent_jit_with_real_cache_validation(tmp_path):
    """A reported cache hit after another publisher wins still costs one compilation."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from types import SimpleNamespace

    from cryoxplorer.optimization.bridge import _install_jit

    gate = Barrier(4)
    built, events, checked = [], [], []

    def prepare(source, **kwargs):
        checked.append(source)
        if built:
            state = "cached"
        else:
            time.sleep(0.08)
            state = "built"
            built.append(source)
        return SimpleNamespace(status=state, cache_key="verified-key", diagnostics=[])

    jit = SimpleNamespace(_prepare_compiled_artifact=prepare, jit_cache_root=lambda root: tmp_path)
    _install_jit(jit, events)

    def run(_):
        gate.wait(timeout=5)
        return jit._prepare_compiled_artifact("kernel", artifact_name="forces", cache_root=None)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(run, range(4)))
    assert built == ["kernel"]
    assert len(checked) == len(events) == 4
    assert sum(e["status"] == "cached" for e in events) == 3
    assert max(e["wait_seconds"] for e in events) >= 0.05
    assert all(e["seconds"] >= e["wait_seconds"] >= 0 for e in events)


def test_retry_is_not_a_steady_batch_and_sizes_stay_distinct(make_run):
    """Finishing one missing candidate cannot be timed as five fresh attempts."""
    from cryoxplorer.optimization.runtime import Shard, _combine

    root = make_run(target=None, max_attempts=21, optimization=auto())
    record = read_run(root)
    shard = Shard(root / "Si", record, record["spec"]["optimization"]["units"][0])
    shard.statuses = {i: "CONVERGED" for i in range(1, 21)}
    shard.atom_counts = {i: 16 if i <= 12 else 64 for i in shard.statuses}
    result = dict(elapsed_seconds=40.0, peak_rss_mb=920, returncode=0, reason="", interrupted=False)
    shard.observe(result, {"start": 1, "size": 5, "retry": True}, 0)
    assert not shard.recent
    for start in (6, 11, 16):
        shard.observe(result, {"start": start, "size": 5}, 0)
    perf = _combine([{"recent": shard.recent}], 21, None)[0]["performance"]
    assert perf["steady_samples"] == 15
    assert perf["by_atoms"] == {
        "16": {"attempted": 5, "converged": 5, "worker_seconds": 40.0},
        "64": {"attempted": 5, "converged": 5, "worker_seconds": 40.0},
    }
    assert perf["mixed_attempts"] == 5
    assert json.loads((shard.part / "performance.jsonl").read_text().splitlines()[0])["decision"] == "retry"


def test_interruption_is_logged_without_charging_an_unstarted_search(make_run, monkeypatch):
    from threading import Event

    from cryoxplorer.workflow.loop import run_unit

    root = make_run(target=None, max_attempts=10, optimization=auto())
    monkeypatch.setenv("FAKE_MODE", "slow_generation")
    monkeypatch.setenv("SLURM_JOB_ID", "105")
    monkeypatch.setenv("SLURM_JOB_END_TIME", str(int(time.time()) + 67))
    report = run_unit(root, 0, Event())
    assert (report["attempted"], report["reason"]) == (0, "slurm_time")
    log = root / "Si/parts/0/performance.jsonl"
    event = json.loads(log.read_text())
    assert event["decision"] == "interrupted" and event["reason"] == "slurm_time"
    assert not report["recent"]


def test_automatic_rejects_changed_atom_count_even_for_same_reduced_formula(make_run, fake_ap):
    from threading import Event

    from cryoxplorer.workflow.loop import run_unit

    script = fake_ap[0]
    script.write_text(
        script.read_text().replace(
            "0 0 0\\n%ENDBLOCK POSITIONS_FRAC", "0 0 0\\nSi 0.5 0.5 0.5\\n%ENDBLOCK POSITIONS_FRAC"
        )
    )
    root = make_run(target=None, max_attempts=1, optimization=auto())
    run_unit(root, 0, Event())
    (item,) = candidate_records(root / "Si")
    assert item["status"] == "INVALID"
    assert not (root / ".first.json").exists()
    assert "actual input" in item["reason"]


def test_automatic_priority_retries_first_result_on_delayed_visibility(make_run):
    from threading import Event

    from cryoxplorer.agent.artifacts import records
    from cryoxplorer.store import artifact_path
    from cryoxplorer.workflow.loop import run_unit

    root = make_run(target=None, max_attempts=2, optimization=auto())
    run_unit(root, 0, Event())
    run = read_run(root)
    first = candidate_records(root / "Si")[0]
    result = artifact_path(root / "Si", first["result_path"])
    hidden = result.rename(result.with_suffix(".delayed"))
    retry = records(root, run, {})
    assert retry.get("retry") and not retry["rows"] and not retry["cursor"]
    hidden.rename(result)
    page = records(root, run, retry["cursor"])
    assert [r["attempt"] for r in page["rows"]] == [1, 2]
    assert not records(root, run, page["cursor"])["rows"]


def test_cross_node_negative_cache_cannot_overwrite_an_elected_result(make_run, monkeypatch):
    """Simulate a second NFS client still seeing a missing first-result marker."""
    from threading import Event

    from cryoxplorer.optimization import runtime
    from cryoxplorer.workflow.loop import run_unit

    root = make_run(target=None, max_attempts=2, formulas=["Si", "Ge"], optimization=auto(2))
    run_unit(root, 0, Event())
    first = root / ".first.json"
    leader = root / ".leader.json"
    previous = {p: p.read_bytes() for p in (first, leader)}
    real_get = runtime._get
    monkeypatch.setattr(runtime, "_get", lambda path: {} if path in previous else real_get(path))
    row = run_unit(root, 1, Event())
    assert row["status"] == "DONE"
    assert all(p.read_bytes() == data for p, data in previous.items())
    for name in ("Si", "Ge"):
        summary = json.loads((root / name / "progress.json").read_text())
        assert summary["performance"]["first"] == json.loads(previous[first])


@pytest.mark.parametrize("field,value", [("start", 2), ("end", 8), ("part", 0), ("part", "../other"), ("threads", 3)])
def test_unsafe_frozen_shard_rejected_even_with_matching_hash(make_run, monkeypatch, field, value):
    """A valid JSON digest alone does not prove a migrated or imported plan is disjoint."""
    import hashlib

    from cryoxplorer.store import canonical, write_json

    monkeypatch.setattr("cryoxplorer.optimization.planning.local_limits", lambda: (2, 10 << 30))
    root = make_run(target=None, max_attempts=6, optimization=auto(2))
    record = read_run(root)
    record["spec"]["optimization"]["units"][1][field] = value
    record["config_hash"] = hashlib.sha256(canonical(record["spec"]).encode()).hexdigest()
    write_json(root / "run.json", record)
    with pytest.raises(ValueError, match="automatic"):
        read_run(root)


def test_stale_negative_lookup_cannot_replace_an_already_published_artifact(make_run, monkeypatch):
    """Another node may see stale ENOENT, even after obtaining the publish lock."""
    from pathlib import Path

    from cryoxplorer.store import commit_candidate

    root = make_run(target=None, max_attempts=1, optimization=auto())
    directory = root / "Si"
    output = Path(read_run(root)["spec"]["output_dir"]) / "Si/generation/Si-1.cell"
    output.parent.mkdir(parents=True)
    output.write_bytes(b"previous structure")
    raw = root / "Si-1.cell"
    raw.write_bytes(b"different structure")
    exists = Path.exists
    monkeypatch.setattr(Path, "exists", lambda p: False if p == output else exists(p))
    with pytest.raises(FileExistsError):
        commit_candidate(directory, 1, "INVALID", raw=raw)
    assert output.read_bytes() == b"previous structure"
    assert not (directory / "records/a00000001.json").exists()


def test_automatic_commit_rejects_out_of_range_or_conflicting_result(make_run):
    from threading import Event

    from cryoxplorer.store import artifact_path, commit_candidate
    from cryoxplorer.workflow.loop import run_unit

    root = make_run(target=None, max_attempts=1, optimization=auto())
    directory = root / "Si"
    run_unit(root, 0, Event())
    (record,) = candidate_records(directory)
    with pytest.raises(ValueError, match="attempt"):
        commit_candidate(directory, 2, "GENERATION_FAILED")
    different = root / "other.res"
    different.write_text("unrelated result")
    with pytest.raises(ValueError, match="Duplicate"):
        commit_candidate(
            directory, 1, "CONVERGED", raw=artifact_path(directory, record["input_path"]), result=different
        )
    assert candidate_records(directory) == [record]


def _replay(make_run, count):
    generated = make_run(target=None, max_attempts=count, chunk=count, generate_only=True)
    assert run_formula(generated, "Si")["generated"] == count
    return make_run(target=None, max_attempts=count, input_candidates=generated, optimization=auto())


def test_replay_recovery_rejects_even_identical_inputs_bound_to_other_attempts(make_run):
    from threading import Event

    from cryoxplorer.store import write_json
    from cryoxplorer.workflow.ingest import _prepare_batch
    from cryoxplorer.workflow.loop import run_unit

    root = _replay(make_run, 2)
    manifest = read_run(root)
    library = manifest["spec"]["libraries"]["Si"]
    (root / "Si").mkdir(exist_ok=True)
    work, batch = _prepare_batch(root, manifest, "Si", 1, 2, library, workspace=root / "Si/.work-0")
    first, second = batch["entries"]
    assert first["input_sha256"] == second["input_sha256"]
    first["attempt"], second["attempt"] = 2, 1
    write_json(work / "batch.json", batch)
    result = run_unit(root, 0, Event())
    assert result["status"] == "FAILED"
    assert "frozen replay" in result["reason"]
    assert not candidate_records(root / "Si")
    assert not (root / ".first.json").exists()


def test_replay_checks_name_and_hash_before_publication_and_on_read(make_run):
    from pathlib import Path
    from threading import Event

    from cryoxplorer.store import commit_candidate, validate_commit
    from cryoxplorer.workflow.loop import run_unit

    root = _replay(make_run, 2)
    directory = root / "Si"
    source = Path(read_run(root)["spec"]["libraries"]["Si"][0]["path"])
    forged = root / source.name
    forged.write_bytes(source.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="frozen replay"):
        commit_candidate(directory, 1, "INVALID", raw=forged)
    with pytest.raises(ValueError, match="frozen replay"):
        commit_candidate(directory, 1, "GENERATION_FAILED")
    with pytest.raises(ValueError, match="requires a relaxation"):
        commit_candidate(directory, 1, "GENERATED", raw=source)
    assert run_unit(root, 0, Event())["status"] == "DONE"
    first, second = candidate_records(directory)
    with pytest.raises(ValueError, match="frozen replay"):
        validate_commit(directory, {**first, "attempt": second["attempt"]})


def test_replay_manifest_reads_are_bounded_across_batches_and_final_packing(make_run, monkeypatch):
    from pathlib import Path
    from threading import Event

    from cryoxplorer.store import artifact_path, formula_paths
    from cryoxplorer.workflow.loop import run_unit

    root = _replay(make_run, 15)
    reads = 0
    read = Path.read_text

    def count(path, *args, **kwargs):
        nonlocal reads
        if path == root / "run.json":
            reads += 1
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", count)
    assert run_unit(root, 0, Event())["status"] == "DONE"
    assert reads == 1
    directory = root / "Si"
    manifest = read_run(root)
    packed = formula_paths(directory, manifest=manifest)[1] / "packed.res"
    assert packed.read_bytes() == b"".join(
        artifact_path(directory, item["result_path"], manifest=manifest).read_bytes()
        for item in candidate_records(directory)
    )


def test_replay_rejects_replacement_of_verified_manifest_during_ap(make_run, monkeypatch):
    from threading import Event

    from cryoxplorer.store import write_json
    from cryoxplorer.workflow.loop import run_unit

    root = _replay(make_run, 2)
    original = ap.execute

    def replace(*args, **kwargs):
        outcome = original(*args, **kwargs)
        write_json(root / "run.json", {**read_run(root), "run_id": "replacement"})
        return outcome

    monkeypatch.setattr(ap, "execute", replace)
    result = run_unit(root, 0, Event())
    assert result["status"] == "FAILED" and "changed" in result["reason"]
    assert not candidate_records(root / "Si")
    assert not (root / ".first.json").exists()


def test_modified_res_is_never_packed_over_previous_output(make_run):
    from threading import Event

    from cryoxplorer.store import artifact_path, checkpoint, formula_paths
    from cryoxplorer.workflow.loop import run_unit

    root = _replay(make_run, 3)
    assert run_unit(root, 0, Event())["status"] == "DONE"
    directory = root / "Si"
    packed = formula_paths(directory)[1] / "packed.res"
    good = packed.read_bytes()
    row = candidate_records(directory)[-1]
    artifact_path(directory, row["result_path"]).write_bytes(b"truncated")
    with pytest.raises(ValueError, match="artifact hash"):
        checkpoint(directory, {"attempted": 3, "converged": 3}, "DONE")
    assert packed.read_bytes() == good
    assert not list(packed.parent.glob(".commit-*"))


@pytest.mark.parametrize("option", ["--chun=1", "--work=1", "--mkl=1", "--omp=1", "--auto-t", "--cpus-p=1"])
def test_automatic_rejects_manual_cli_aliases_even_at_defaults(option):
    from cryoxplorer.cli import _workflow_args

    common = ["--formula", "Si", "--backend", "symmetrix", option]
    manual = _workflow_args("run", common)
    assert (manual.workers, manual.mkl_threads, manual.chunk_size) == (1, 1, 1)
    with pytest.raises(SystemExit) as error:
        _workflow_args("run", [*common, "--auto-optimize", "--cpu-budget", "4"])
    assert error.value.code == 2
