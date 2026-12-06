import errno
import fcntl
import io
import signal
import subprocess
import sys

import pytest
from rich.console import Console

from cryoxplorer import cli
from cryoxplorer.progress import ProgressDisplay, progress_totals, watch_status
from cryoxplorer.records import write_json
from cryoxplorer.slurm import scheduler
from cryoxplorer.slurm.status import status
from cryoxplorer.store import checkpoints as checkpoint_store


def spec(mode="generate", target=None):
    return {"mode": mode, "formulas": ["Si", "Ge"], "max_attempts": 1000, "target_successes": target}


def row(formula="Si", status="RUNNING", **counts):
    return {"formula": formula, "status": status, "attempted": 0, "generated": 0, "converged": 0, "failed": 0, **counts}


def test_generation_attempts_failures_and_formula_completion_are_distinct():
    output = io.StringIO()
    console = Console(file=output, force_terminal=True, width=100)
    with ProgressDisplay(spec(), console=console) as display:
        display.update(
            [
                row(attempted=1000, generated=999, failed=1, status="DONE"),
                row("Ge", attempted=10, generated=10, status="FAILED"),
            ],
            final=True,
        )
        assert len(display.bars.tasks) == 2
        assert display.bars.tasks[0].completed == 2
        assert display.bars.tasks[1].completed == 1010
        assert display.bars.tasks[1].total == 2000
        assert "已生成 1009" in display.summary and "失败 1" in display.summary
        assert "等待新结果" not in display.summary
    assert "公式已结束" in output.getvalue()


def test_success_target_uses_convergence_not_attempts_or_worker_exit():
    with ProgressDisplay(spec("search", 500), enabled=False) as display:
        display.update([row(attempted=800, converged=400, failed=400, status="STOPPED"), row("Ge")])
        assert display.key == "converged"
        assert display.bars.tasks[0].completed == 1
        assert display.bars.tasks[1].completed == 400
        assert display.bars.tasks[1].total == 1000
        # The rotating running formula shows attempts, not the generation-only counter.
        display.update([row(attempted=800, converged=400, failed=400), row("Ge", status="PENDING")])
        assert "已尝试 800" in display.detail


def test_replay_total_stops_at_frozen_input_count():
    config = dict(spec("replay"), libraries={"Si": [{}] * 3, "Ge": [{}] * 2000})
    assert progress_totals(config) == {"Si": 3, "Ge": 1000}


def test_plain_output_is_throttled_and_resume_does_not_count_old_work_as_speed():
    timestamp = [0]
    output = io.StringIO()
    console = Console(file=output, force_terminal=False)
    with ProgressDisplay(spec(), console=console, clock=lambda: timestamp[0]) as display:
        display.update([row(attempted=500), row("Ge")])
        assert "等待新结果" in display.summary and "0.00 个/秒" not in display.summary
        timestamp[0] = 5
        display.update([row(attempted=510), row("Ge")])
        assert "速度 2.00" in display.summary
        assert "Ge" in display.detail
        assert len(output.getvalue().splitlines()) == 1
        timestamp[0] = 30
        display.update([row(attempted=520), row("Ge")])
        display.update([row(attempted=520), row("Ge")], final=True)
    text = output.getvalue()
    assert len(text.splitlines()) == 3
    assert "\x1b" not in text


def test_no_progress_emits_nothing():
    output = io.StringIO()
    with ProgressDisplay(spec(), enabled=False, console=Console(file=output)) as display:
        display.update([row(), row("Ge")], final=True)
    assert output.getvalue() == ""


def test_watch_interrupt_only_exits_observer_and_never_changes_run(make_run, monkeypatch):
    root = make_run(target=1)
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}

    def interrupt(_):
        raise KeyboardInterrupt

    monkeypatch.setattr("cryoxplorer.progress.time.sleep", interrupt)
    assert watch_status(root, no_progress=True) == 130
    after = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert after == before


def test_watch_finishes_and_reports_failed_formula_without_running_worker(make_run):
    root = make_run(target=1)
    write_json(root / "Si/progress.json", {"status": "FAILED", "converged": 0, "attempted": 1})
    assert cli.main(["status", str(root), "--watch", "--no-progress"]) == 1
    write_json(root / "Si/progress.json", {"status": "DONE", "converged": 1, "attempted": 1})
    assert cli.main(["status", str(root), "--watch", "--no-progress"]) == 0


def test_watch_and_json_are_mutually_exclusive(tmp_path):
    with pytest.raises(SystemExit) as error:
        cli.main(["status", str(tmp_path), "--watch", "--json"])
    assert error.value.code == 2


def test_scheduler_polling_is_cached_but_formula_snapshots_stay_live(make_run, monkeypatch):
    root = make_run(target=1)
    calls = []
    timestamp = [0]
    monkeypatch.setattr("cryoxplorer.slurm.status.time.monotonic", lambda: timestamp[0])
    monkeypatch.setattr(
        "cryoxplorer.slurm.status.query_jobs",
        lambda *args: calls.append(args) or scheduler.SchedulerQuery({"100_0": "PENDING"}),
    )
    write_json(root / "submissions/job.json", {"job_id": "100", "sequence": 0, "indices": [0], "offset": 0})
    cache = {}
    assert status(root, scheduler_cache=cache)["tasks"][0]["status"] == "PENDING"
    timestamp[0] = 1
    write_json(root / "Si/progress.json", {"status": "DONE", "converged": 1})
    assert status(root, scheduler_cache=cache)["tasks"][0]["status"] == "DONE"
    assert len(calls) == 1
    timestamp[0] = 10
    status(root, scheduler_cache=cache)
    assert len(calls) == 2


def test_status_probes_worker_lock_with_read_lock_for_nfs(make_run, monkeypatch):
    root = make_run(target=1)
    (root / ".locks").mkdir()
    (root / ".locks/Si.lock").touch()
    original = fcntl.flock

    def nfs_probe(fd, flags):
        if flags & fcntl.LOCK_EX:
            raise OSError(errno.EBADF, "NFS exclusive lock requires a writable handle")
        return original(fd, flags)

    monkeypatch.setattr(fcntl, "flock", nfs_probe)
    assert status(root)["tasks"][0]["status"] == "PENDING"


def test_sigint_to_watch_does_not_launch_or_signal_any_worker(make_run, fake_ap):
    root = make_run(target=1)
    process = subprocess.Popen(
        [sys.executable, "-m", "cryoxplorer", "status", str(root), "--watch"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        # The plain initial summary confirms the observer has entered its monitoring loop.
        import select

        ready, _, _ = select.select([process.stdout], [], [], 10)
        assert ready
        assert "公式已结束" in process.stdout.readline()
        process.send_signal(signal.SIGINT)
        output, error = process.communicate(timeout=10)
        assert process.returncode == 130, (output, error)
        assert not fake_ap[1].exists()
        assert not (root / "Si/progress.json").exists()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def test_finite_candidate_count_updates_total_after_preparation():
    config = {"mode": "generate", "formulas": ["SrTiO3"], "num_structures": None, "generation_kind": "candidates"}
    assert progress_totals(config) == {"SrTiO3": None}
    with ProgressDisplay(config, enabled=False) as display:
        assert display.bars.tasks[1].total is None
        display.update([row("SrTiO3", candidate_count=8, generated=3, attempted=3)])
        assert display.bars.tasks[1].total == 8
        assert display.bars.tasks[1].completed == 3
        assert display.totals["SrTiO3"] == 8


def tcsp_spec(mode="generate", limit=None, formulas=("CePb3",)):
    return {
        "mode": mode,
        "generator": "tcsp",
        "generation_kind": "candidates",
        "formulas": list(formulas),
        "num_structures": limit,
        "generator_config": {"topn": 10},
    }


def activity(name, size=None):
    result = {"name": name, "started_at": "1970-01-01T00:16:30+00:00"}
    if size is not None:
        result["batch_size"] = size
    return result


@pytest.mark.parametrize("limit", [None, 1000])
@pytest.mark.parametrize("interactive", [False, True])
def test_tcsp_preparation_has_activity_without_a_fabricated_total(limit, interactive):
    output = io.StringIO()
    with ProgressDisplay(
        tcsp_spec(limit=limit),
        console=Console(file=output, force_terminal=interactive, width=180),
        clock=lambda: 10,
        wall_clock=lambda: 1000,
    ) as display:
        display.update([row("CePb3", activity=activity("preparing_candidates"))])
        assert display.active
        assert display.bars.tasks[1].visible is False
        assert display.bars.tasks[1].total is None
        assert "正在准备候选" in display.detail and "CePb3" in display.detail
        assert "topn=10" in display.detail and "阶段用时 10 秒" in display.detail
        assert "速度" not in display.summary and "剩余" not in display.summary
    text = output.getvalue()
    assert "正在准备候选" in text
    assert "0/?" not in text and "0.00 个/秒" not in text and "%" not in text
    if not interactive:
        assert "\x1b" not in text


def test_tcsp_frozen_count_and_processing_are_distinct_from_generation():
    with ProgressDisplay(tcsp_spec(mode="search", limit=1000), enabled=False) as display:
        display.update([row("CePb3", activity=activity("checking_candidates"))])
        assert "校验冻结候选" in display.detail and "正在准备候选" not in display.detail
        assert not display.bars.tasks[1].visible
        display.update(
            [row("CePb3", candidate_count=8, attempted=3, converged=2, failed=1, activity=activity("relaxing", 3))]
        )
        assert display.bars.tasks[1].visible and display.bars.tasks[1].total == 8
        assert display.bars.tasks[1].completed == 3
        assert "弛豫处理" in display.label and "已处理 3/8" in display.detail
        assert "本批计划处理 3 个" in display.detail
        assert "收敛 2" in display.summary and "失败候选 1" in display.summary
        display.update([row("CePb3", status="DONE", candidate_count=8, attempted=8, converged=7, failed=1)], final=True)
        assert not display.active and display.fraction.startswith("8/8")
        assert display.bars.tasks[0].completed == 1


def test_mixed_parallel_tcsp_work_never_uses_a_partial_global_denominator():
    with ProgressDisplay(tcsp_spec(formulas=("A", "B", "C", "D")), enabled=False) as display:
        display.update(
            [
                row("A", activity=activity("preparing_candidates")),
                row("B", candidate_count=8, attempted=3, generated=3, activity=activity("committing_candidates", 3)),
                row("C", status="DONE", candidate_count=2, attempted=2, generated=2),
                row("D", status="PENDING"),
            ]
        )
        assert not display.bars.tasks[1].visible and display.fraction == ""
        assert "运行 2" in display.summary and "等待 1" in display.summary and "正常结束 1" in display.summary
        assert "候选数量已确定 2/4" in display.summary and "已提交 5" in display.summary
        assert "速度" not in display.summary and "剩余" not in display.summary
        assert "当前查看：A" in display.detail
        display.update(
            [
                row("A", status="FAILED", reason="generation_candidate_timeout"),
                row("B", status="STOPPED", candidate_count=8, attempted=3, generated=3, reason="interrupted"),
                row("C", status="DONE", candidate_count=2, attempted=2, generated=2),
                row("D", status="DONE", candidate_count=1, attempted=1, generated=1),
            ],
            final=True,
        )
        assert display.bars.tasks[0].completed == 4
        assert "正常结束 2" in display.summary and "失败 1" in display.summary and "停止 1" in display.summary
        assert not display.active and not display.bars.tasks[1].visible


@pytest.mark.parametrize(
    "state,reason",
    [
        ("FAILED", "generation_exit_1"),
        ("STOPPED", "interrupted"),
        ("STOPPED", "time_budget"),
        ("UNKNOWN", "scheduler_unknown"),
    ],
)
def test_terminal_and_unknown_states_override_stale_activity(state, reason):
    with ProgressDisplay(tcsp_spec(), enabled=False) as display:
        display.update(
            [row("CePb3", status=state, reason=reason, activity=activity("preparing_candidates"))], final=True
        )
        assert not display.active and "正在准备候选" not in display.detail
        assert reason in display.detail and state in display.detail
        assert "0/?" not in display.detail and "速度" not in display.summary


def test_airss_activity_has_known_attempts_before_first_result():
    config = {"mode": "generate", "formulas": ["Si"], "num_structures": 1000, "generation_kind": "seed"}
    with ProgressDisplay(config, enabled=False) as display:
        display.update([row(activity=activity("generating", 100))])
        assert display.bars.tasks[1].total == 1000 and display.bars.tasks[1].visible
        assert "AIRSS 尝试" in display.label and "本批计划处理 100 个" in display.detail
        assert "批次结束后更新计数" in display.detail
        assert "0.00 个/秒" not in display.summary
        display.update([row(attempted=100, generated=99, failed=1)])
        assert display.bars.tasks[1].completed == 100
        assert "已生成 99" in display.summary and "生成失败 1" in display.summary


def test_airss_search_reports_built_candidates_and_relaxation_separately():
    config = {"mode": "search", "formulas": ["Si"], "num_structures": 10, "generation_kind": "seed"}
    with ProgressDisplay(config, enabled=False) as display:
        display.update(
            [
                row(
                    attempted=4,
                    converged=1,
                    failed=3,
                    statuses={"GENERATION_FAILED": 1, "INVALID": 1, "NONCONVERGED": 1, "CONVERGED": 1},
                    activity=activity("searching", 2),
                )
            ]
        )
        assert "已生成候选 3" in display.summary and "收敛 1" in display.summary
        assert "正在生成并弛豫" in display.detail and "已尝试 4" in display.detail


def test_replay_is_not_labelled_random_airss_generation():
    config = {
        "mode": "replay",
        "generator": "airss",
        "generation_kind": "seed",
        "num_structures": None,
        "formulas": ["Si"],
        "libraries": {"Si": [{}] * 3},
    }
    with ProgressDisplay(config, enabled=False) as display:
        display.update([row(attempted=1, converged=1, activity=activity("relaxing", 2))])
        assert display.bars.tasks[1].total == 3
        assert "AIRSS" not in display.label and "随机生成" not in display.detail
        assert "已处理 1/3" in display.detail


def test_legacy_cache_without_activity_or_known_pool_is_not_guessed():
    with ProgressDisplay(tcsp_spec(), enabled=False) as display:
        display.update([row("CePb3", activity={"name": [], "started_at": "invalid"})])
        assert display.active and "阶段信息未上报" in display.detail
        assert "本次观察" in display.detail and "0/?" not in display.detail
        assert "速度" not in display.summary


def test_slurm_display_terminal_hint_does_not_change_submission_guard(make_run, monkeypatch):
    from cryoxplorer.slurm.execution import submit

    root = make_run(target=None, max_attempts=1)
    write_json(root / "submissions/job.json", {"job_id": "100", "sequence": 0, "indices": [0], "offset": 0})
    write_json(
        root / "Si/progress.json",
        {"status": "STOPPED", "reason": "time_budget", "attempted": 0, "activity": activity("preparing_candidates")},
    )
    monkeypatch.setattr(
        "cryoxplorer.slurm.status.query_jobs", lambda *args: scheduler.SchedulerQuery({"100_0": "RUNNING"})
    )
    state = status(root)
    task = state["tasks"][0]
    assert task["status"] == "RUNNING" and task["display_status"] == "STOPPED"
    with ProgressDisplay(tcsp_spec(formulas=("Si",)), enabled=False) as display:
        display.update([task])
        assert not display.active and "STOPPED" in display.detail and "time_budget" in display.detail
    with pytest.raises(RuntimeError, match="active"):
        submit(root)


def test_activity_cache_never_publishes_results_or_changes_returned_counters(tmp_path, monkeypatch):
    from cryoxplorer import records

    def forbidden(*args, **kwargs):
        raise AssertionError("UI activity update cannot read a run or publish scientific artifacts")

    monkeypatch.setattr(checkpoint_store, "read_run", forbidden)
    monkeypatch.setattr(checkpoint_store, "artifact_path", forbidden)
    counters = {"attempted": 0, "generated": 0, "converged": 0}
    directory = tmp_path / "Si"
    result = records.checkpoint(directory, counters, "RUNNING", activity=activity("generating", 2), cache_only=True)
    cached = records.cached_progress(directory)
    assert cached["activity"]["batch_size"] == 2
    assert "activity" not in result and counters == {"attempted": 0, "generated": 0, "converged": 0}
    assert [p.name for p in directory.iterdir()] == ["progress.json"]


def test_display_import_and_render_do_not_load_models_or_launch_science():
    code = """import sys
from cryoxplorer.progress import ProgressDisplay
spec = {'mode': 'generate', 'formulas': ['SrTiO3'], 'generator': 'tcsp', 'num_structures': 1000,
        'generator_config': {'topn': 10}}
with ProgressDisplay(spec, enabled=False) as display:
    display.update([{'formula': 'SrTiO3', 'status': 'RUNNING', 'activity': {'name': 'preparing_candidates'}}])
assert not any(name in sys.modules for name in ('torch', 'transformers', 'chgnet', 'cryoxplorer.generation.tcsp'))
"""
    subprocess.run([sys.executable, "-B", "-c", code], check=True)


def test_plain_terminal_reports_phase_changes_without_waiting_for_throttle():
    output = io.StringIO()
    tick = [0]
    with ProgressDisplay(
        tcsp_spec(), console=Console(file=output, force_terminal=False), clock=lambda: tick[0]
    ) as display:
        display.update([row("CePb3", activity=activity("preparing_candidates"))])
        tick[0] = 1
        display.update([row("CePb3", candidate_count=8, activity=activity("committing_candidates", 3))])
        assert len(output.getvalue().splitlines()) == 2
    assert "正在准备候选" in output.getvalue() and "正在提交结构记录" in output.getvalue()


def test_tcsp_no_progress_and_scheduler_waiting_are_quiet_or_explicit():
    output = io.StringIO()
    with ProgressDisplay(tcsp_spec(), enabled=False, console=Console(file=output, force_terminal=True)) as display:
        display.update([row("CePb3", activity=activity("preparing_candidates"))])
    assert output.getvalue() == ""
    with ProgressDisplay(tcsp_spec(), enabled=False) as display:
        display.update([row("CePb3", status="PENDING", scheduler_state="CONFIGURING")])
        assert not display.active and "等待调度" in display.detail
        assert "正在准备候选" not in display.detail and "0/?" not in display.detail
