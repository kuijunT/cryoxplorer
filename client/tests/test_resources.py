"""Per-system resource aggregation, synchronization, offline cache and CSV checks."""

import csv
import io
import json
import threading
import time
from pathlib import Path
from uuid import uuid4

import pytest
from matcsg_client import connections, usage
from matcsg_client.cache import Index, resources
from matcsg_client.settings import Preferences
from matcsg_client.workbench import Workbench


def _entry():
    tasks = [dict(formula=name, status="DONE", attempted=10, converged=6) for name in ("Si", "C")]
    return dict(
        id=uuid4().hex,
        environment="local",
        imported=False,
        systems=["Si", "C"],
        settings={},
        state={"status": "DONE", "tasks": tasks},
    )


def _item(entry, index, left, readings, *, status="DONE"):
    points = []
    for i, (cpu, rss, gpu, vram) in enumerate(readings):
        points.append({"seq": i + 1, "time": left + 5 * i, "dt": 5, "cpu": cpu, "rss": rss, "sm": gpu, "vram": vram})
    count = len(points)
    end = left + count * 5
    summary = dict(
        experiment=entry["id"],
        task=entry["systems"][index],
        instance=uuid4().hex,
        index=index,
        uses_gpu=True,
        node="node1",
        start=left,
        through=end,
        end=None if status == "RUNNING" else end,
        status=status,
        seq=count,
        sealed=0,
        archive_bytes=0,
        cpus=2,
        sampled=count * 5,
        cpu_seconds=sum(row["cpu"] * row["dt"] for row in points),
    )
    return {"summary": summary, "points": points, "cursor": {"seq": count, "archive": 0, "status": status}}


def _page(*items):
    return dict(items=list(items), jobs=[], timestamp=200, synced=201, resumes=[], warnings=[], more=False)


def _register(index, entry):
    row = entry.copy()
    state = row.pop("state")
    index.register(row.pop("environment"), row)
    index.status(entry["id"], state)


def test_parallel_union_peak_and_time_weighted_gpu_do_not_add():
    entry = _entry()
    page = _page(
        _item(entry, 0, 100, [(1, 80, 75, 10), (1, 10, 35, 5)], status="STOPPED"),
        _item(entry, 1, 100, [(2, 15, 60, 7), (2, 60, 40, 20)]),
        _item(entry, 0, 130, [(1, 55, None, None)]),
    )
    page["resumes"] = [130]
    result = usage.report(entry, page)
    summary = result["total"]
    assert summary["elapsed"] == 15 and summary["cumulative"] == 25 and summary["paused"] == 20
    assert summary["cpu_hours"] == pytest.approx(35 / 3600) and summary["efficiency"] == 70
    assert summary["gpu_hours"] is None and summary["gpu_average"] == 57.5 and summary["gpu_seconds"] == 10
    assert summary["peak_rss"] == 95 and summary["peak_vram"] == 25
    assert summary["converged"] == 12 and summary["throughput"] == 4800
    assert result["series"][0]["sm"] == 75 and result["series"][0]["cpu"] == 3
    assert result["series"][2]["rss"] is None and result["series"][-1]["vram"] is None
    selected = usage.report(entry, page, task="C")
    assert selected["tasks"][0]["instances"] == 2
    assert selected["tasks"][1]["paused"] == 0
    assert len(selected["series"]) == 2 and selected["series"][1]["rss"] == 60
    with pytest.raises(ValueError, match="task"):
        usage.report(entry, page, task="Other")
    with pytest.raises(ValueError, match="seconds"):
        usage.report(entry, page, window=60)


@pytest.mark.parametrize("legacy", [True, False])
def test_cpu_counter_drop_preserves_lower_bound_after_resume_and_reconnect(tmp_path, legacy):
    entry = _entry()
    db = Index(tmp_path / "index.db")
    _register(db, entry)
    lost = _item(entry, 0, 100, [(2, 7, None, None), (1, 6, None, None)])
    lost["points"][0]["weights"] = {"cpu": 4}
    lost["points"][1]["cpu"] = None
    lost["summary"].update(cpu_seconds=1)
    if not legacy:
        lost["summary"].update(cpu_seconds=9, final_cpu_seconds=1, cpu_incomplete=True)
    resumed = _item(entry, 0, 120, [(1, 8, None, None)])
    other = _item(entry, 1, 100, [(1, 6, None, None)])
    for _ in range(2):
        resources.insert(db, entry, _page(dict(lost, points=lost["points"][:1])))
        resources.insert(db, entry, _page(dict(lost, points=lost["points"][1:]), resumed, other))
    measured = 8 if legacy else 9
    for scope in (None, -1, 0, 1):
        page = resources.read(db, entry["id"], scope=scope)
        report = usage.report(entry, page)
        assert "cpu_incomplete" in report["warnings"]
        assert report["total"]["instances"] == 3
        for row, seconds in [(report["total"], measured + 10), (report["tasks"][0], measured + 5)]:
            assert row["cpu_hours"] is None and row["efficiency"] is None
            assert row["cpu_hours_lower_bound"] == pytest.approx(seconds / 3600)
        assert report["tasks"][1]["cpu_hours"] == pytest.approx(5 / 3600)
        assert report["tasks"][1]["efficiency"] == 50
        rows = list(csv.DictReader(io.StringIO(usage.csv_report(report).decode("utf-8-sig"))))
        assert rows[0]["cpu_core_hours"] == rows[1]["cpu_efficiency_pct"] == ""
        assert float(rows[1]["cpu_core_hours_lower_bound"]) == pytest.approx((measured + 5) / 3600)
        assert rows[2]["cpu_core_hours_lower_bound"] == ""
    assert lost["summary"]["cpu_seconds"] == (1 if legacy else 9)


def test_cpu_counter_gap_uses_valid_duration_and_tolerates_rounding(tmp_path):
    entry = _entry()
    db = Index(tmp_path / "index.db")
    _register(db, entry)
    item = _item(entry, 0, 100, [(2, 7, None, None)])
    item["points"][0]["weights"] = {"cpu": 4}
    item["summary"]["cpu_seconds"] = 7.99
    resources.insert(db, entry, _page(item))
    report = usage.report(entry, resources.read(db, entry["id"], scope=-1))
    assert "cpu_incomplete" not in report["warnings"]
    assert report["total"]["cpu_hours"] == pytest.approx(7.99 / 3600)


@pytest.mark.parametrize("weights", [[], {"cpu": -1}, {"cpu": 6}, {"cpu": True}])
def test_invalid_cpu_duration_cannot_advance_cursor(tmp_path, weights):
    entry = _entry()
    db = Index(tmp_path / "index.db")
    _register(db, entry)
    item = _item(entry, 0, 100, [(1, 7, None, None)])
    item["points"][0]["weights"] = weights
    with pytest.raises(ValueError, match="sample"):
        resources.insert(db, entry, _page(item))
    assert not resources.cursor(db, entry["id"])


def test_slurm_queue_and_allocated_hours_are_independent_of_load():
    entry = _entry()
    entry["settings"] = {"slurm": {}}
    page = _page(_item(entry, 0, 100, [(1, 5, 10, 20)]), _item(entry, 1, 100, [(1, 1, None, None)]))
    page["jobs"] = [
        dict(
            job=f"23_{i}",
            index=i,
            node="heat",
            submit=88,
            start=99,
            end=109,
            state="COMPLETED",
            cpu_seconds=7,
            seconds=10,
            cpus=4,
            gpus=2,
            suspended=0,
        )
        for i in (0, 1)
    ]
    summary = usage.report(entry, page)["total"]
    assert summary["queue"] == 11 and summary["allocated_hours"] == 80 / 3600
    assert summary["gpu_hours"] == 40 / 3600 and summary["slurm_cpu_hours"] == 14 / 3600
    assert summary["cpu_hours"] == 10 / 3600 and summary["peak_vram"] is None
    assert summary["nodes"] == ["heat", "node1"]
    page["items"][0]["summary"]["cpu_incomplete"] = True
    incomplete = usage.report(entry, page)["total"]
    assert incomplete["cpu_hours"] is incomplete["efficiency"] is None
    assert incomplete["cpu_hours_lower_bound"] == 10 / 3600
    assert incomplete["slurm_cpu_hours"] == 14 / 3600 and incomplete["allocated_hours"] == 80 / 3600
    page["items"] = []
    fallback = usage.report(entry, page)["total"]
    assert fallback["source"] == "slurm" and fallback["elapsed"] == 10 and fallback["cpu_hours"] == 14 / 3600


def test_history_and_stale_measurements_use_missing_not_zero():
    entry = _entry()
    entry["imported"] = True
    for task in entry["state"]["tasks"]:
        task.update(wall_seconds=80, cpu_seconds=45)
    data = usage.report(entry, _page())
    assert data["total"]["cumulative"] == 160 and data["total"]["elapsed"] is None
    assert data["total"]["cpu_hours"] == 90 / 3600 and data["total"]["source"] == "ap"
    assert data["total"]["peak_rss"] is None and data["total"]["throughput"] is None
    page = _page(_item(entry, 0, 30, [(2, 500, 40, 700)], status="RUNNING"))
    assert "stale" in usage.report(entry, page)["warnings"]
    assert usage.report(entry, page)["total"]["current"]["cpu"] is None
    page["timestamp"] = 40
    assert usage.report(entry, page)["total"]["current"]["cpu"] == 2


def test_stale_gpu_worker_does_not_turn_partial_live_values_into_experiment_totals():
    entry = _entry()
    current = _item(entry, 0, 190, [(1, 50, 30, 60)], status="RUNNING")
    expired = _item(entry, 1, 80, [(1, 100, 40, 120)], status="RUNNING")
    report = usage.report(entry, _page(current, expired))
    assert "stale" in report["warnings"]
    assert report["tasks"][0]["current"]["sm"] == 30
    assert all(report["total"]["current"][key] is None for key in usage.METRICS)


def test_resume_after_lost_final_checkpoint_displays_the_new_live_instance():
    entry = _entry()
    entry["state"]["tasks"][0]["status"] = "RUNNING"
    previous = _item(entry, 0, 50, [(1, 50, 30, 60)], status="RUNNING")
    current = _item(entry, 0, 190, [(2, 100, 40, 120)], status="RUNNING")
    report = usage.report(entry, _page(current, previous))
    assert "interrupted" in report["warnings"]
    assert report["tasks"][0]["current"]["cpu"] == 2
    assert report["tasks"][0]["current"]["cpus"] == 2
    assert report["tasks"][0]["throughput"] is None
    assert report["total"]["cpu_hours"] == pytest.approx(15 / 3600)


def test_partial_slurm_accounting_cannot_inflate_efficiency():
    entry = _entry()
    entry["settings"] = {"slurm": {}}
    page = _page(*(_item(entry, i, 100, [(3, 5, 10, 20)]) for i in (0, 1)))
    for i, item in enumerate(page["items"]):
        item["summary"]["job"] = f"23_{i}"
    page["jobs"] = [
        dict(
            job="23_0",
            index=0,
            node="n",
            submit=99,
            start=100,
            end=105,
            state="COMPLETED",
            cpu_seconds=15,
            seconds=5,
            cpus=4,
            gpus=1,
            suspended=0,
        )
    ]
    report = usage.report(entry, page)
    assert "accounting_unavailable" in report["warnings"]
    assert report["tasks"][0]["efficiency"] == 75
    assert report["total"]["cpu_hours"] == 30 / 3600
    for key in ("allocated_hours", "gpu_hours", "efficiency", "slurm_cpu_hours"):
        assert report["total"][key] is None


def test_partial_observations_do_not_overstate_efficiency_or_throughput():
    entry = _entry()
    first = _item(entry, 0, 100, [(1, 2, None, None)])
    second = _item(entry, 1, 100, [(1, 1, None, None)], status="INTERRUPTED")
    for page, flag in [(_page(first), "partial"), (_page(first, second), "interrupted")]:
        result = usage.report(entry, page)
        assert flag in result["warnings"]
        assert result["total"]["throughput"] is None and result["total"]["efficiency"] is None
        assert result["tasks"][0]["throughput"] == 7200


def test_parallel_worker_does_not_hide_another_tasks_missing_interval():
    entry = _entry()
    first = _item(entry, 0, 100, [(1, 2, None, None)] * 3)
    second = _item(entry, 1, 100, [(1, 1, None, None)] * 3)
    second["points"].pop(1)
    second["summary"]["sampled"] = 10
    result = usage.report(entry, _page(first, second), task="C")
    assert "gaps" in result["warnings"]
    assert result["series"][1]["cpu"] is None
    assert result["tasks"][1]["sampled"] == 10


def test_chart_cap_windows_and_archived_aligned_peaks():
    entry = _entry()
    a = _item(entry, 0, 0, [(1, 30, 20, 10)] * 2000)
    page = _page(a)
    assert len(usage.report(entry, page, window=300)["series"]) == 60
    assert len(usage.report(entry, page, window=1800)["series"]) == 360
    for interval in (3600, 0):
        series = usage.report(entry, page, window=interval)["series"]
        assert len(series) <= 600 and series[-1]["time"] == 10000
    a = _item(entry, 0, 120, [(1, 60, 80, 20), (2, 10, 15, 5)])
    b = _item(entry, 1, 120, [(1, 20, 15, 2), (2, 40, 40, 30)])
    for item in (a, b):
        first, last = item["points"]
        slots = [[p["time"] - 120, 5, p["rss"], p["sm"], p["vram"]] for p in (first, last)]
        item["points"] = [{**last, "time": 120, "dt": 10, "cpu": 1.5, "slots": slots}]
    total = usage.report(entry, _page(a, b))["total"]
    assert total["peak_rss"] == 80 and total["peak_vram"] == 35 and total["gpu_average"] == 60


def test_rebuildable_cache_compaction_duplicates_and_rollback(tmp_path):
    db = Index(tmp_path / "index.db")
    entry = _entry()
    _register(db, entry)
    uid = entry["id"]
    a = _item(entry, 0, 0, [(1, 80, None, None), (1, 90, None, None)])
    for _ in range(2):
        resources.insert(db, entry, _page(a))
    assert len(resources.read(db, uid)["items"][0]["points"]) == 2
    assert resources.cursor(db, uid)[a["summary"]["instance"]]["seq"] == 2
    a["summary"].update(sealed=2, archive_bytes=100)
    a["cursor"]["archive"] = 100
    a["points"] = [dict(a["points"][1], time=0, dt=10, slots=[[0, 5, 80, None, None], [5, 5, 90, None, None]])]
    resources.insert(db, entry, _page(a))
    assert len(resources.read(db, uid)["items"][0]["points"]) == 1
    b = _item(entry, 0, 20, [(1, 80, None, None)])
    a["summary"]["experiment"] = uuid4().hex
    with pytest.raises(ValueError, match="identity"):
        resources.insert(db, entry, _page(b, a))
    assert len(resources.read(db, uid)["items"]) == 1
    b["points"][0]["cpu"] = float("nan")
    with pytest.raises(ValueError, match="sample"):
        resources.insert(db, entry, _page(b))
    db.reset(uid)
    assert resources.read(db, uid) is None and not resources.cursor(db, uid)


def test_minute_cache_preserves_cross_boundary_peaks_and_late_workers(tmp_path):
    db = Index(tmp_path / "index.db")
    entry = _entry()
    uid = entry["id"]
    _register(db, entry)
    a = _item(entry, 0, 58, [(1, 10, 40, 2), (2, 40, 30, 9)])
    b = _item(entry, 1, 59, [(1, 30, 60, 3), (2, 15, 35, 6)])
    b["points"][0]["slots"] = [[0, 2, 30, 90, 3], [2, 3, 10, 40, 5]]
    for item in (a, b, a):
        resources.insert(db, entry, _page(item))
        reference = resources.read(db, uid)
        for scope in (-1, 0, 1):
            task = None if scope < 0 else entry["systems"][scope]
            cached = usage.report(entry, resources.read(db, uid, scope=scope), task)
            assert cached == usage.report(entry, reference, task)
    assert cached["total"]["peak_rss"] == 55 and cached["total"]["peak_vram"] == 15
    db.reset(uid)
    with db.connection() as connection:
        assert not connection.execute("SELECT * FROM resource_minute").fetchall()


def test_paginated_archive_replaces_only_covered_raw_samples(tmp_path):
    db = Index(tmp_path / "index.db")
    entry = _entry()
    uid = entry["id"]
    _register(db, entry)
    item = _item(entry, 0, 0, [(1, 7, None, None)] * 24)
    resources.insert(db, entry, _page(item))
    assert resources.read(db, uid, scope=-1)["totals"][-1][0] == 120
    item["summary"].update(sealed=24, archive_bytes=200)
    for offset in (0, 60):
        item["points"] = [dict(seq=(offset + 60) // 5, time=offset, dt=60, cpu=1, rss=7, sm=None, vram=None)]
        item["cursor"].update(archive=100 if offset == 0 else 200)
        resources.insert(db, entry, dict(_page(item), more=offset == 0))
        cached = resources.read(db, uid, scope=0)
        assert len(cached["items"][0]["points"]) == (13 if offset == 0 else 2)
        assert cached["totals"][0][0] == cached["totals"][-1][0] == 120


@pytest.mark.parametrize(
    "slots",
    [
        [[0, 5, 7, 101, 20]],
        [[0, 2, 7, 30, 20], [1, 3, 7, 40, 20]],
        [[0, 2, 7, 30, 20]],
        [[0, 5, 7, 30, -1]],
        [[0, 5, 7, 30]],
    ],
)
def test_invalid_driver_subsamples_leave_cursor_unchanged(tmp_path, slots):
    db = Index(tmp_path / "index.db")
    entry = _entry()
    _register(db, entry)
    item = _item(entry, 0, 100, [(1, 7, 30, 20)])
    item["points"][0]["slots"] = slots
    with pytest.raises(ValueError, match="sample"):
        resources.insert(db, entry, _page(item))
    assert resources.read(db, entry["id"]) is None and not resources.cursor(db, entry["id"])


def test_disconnect_cache_legacy_and_csv_injection(tmp_path, monkeypatch):
    work = Workbench(tmp_path)
    entry = _entry()
    uid = entry["id"]
    _register(work.index, entry)
    work.capabilities["local"] = {"core": "old"}
    try:
        assert "upgrade" in work.usage(uid)["warnings"]
        work.capabilities["local"] = {"features": ["usage"]}
        a = _item(entry, 0, 100, [(1, 2, None, None)])
        monkeypatch.setattr(work, "call", lambda *args: _page(a))
        result = work.usage(uid)
        assert result["series"][0]["rss"] == 2

        def disconnect(*args):
            raise ConnectionError("test disconnection")

        monkeypatch.setattr(work, "call", disconnect)
        cached = work.usage(uid)
        assert cached["offline"] and cached["synced"] == result["synced"]
        assert cached["series"] == result["series"] and cached["synced"] <= time.time()
        cached["tasks"][1]["task"] = " =1+1"
        output = list(csv.DictReader(io.StringIO(usage.csv_report(cached).decode("utf-8-sig"))))
        assert len(output) == 3 and output[-1]["scope"] == "' =1+1"
        assert output[0]["peak_rss_bytes"] == "2" and output[0]["peak_vram_bytes"] == ""
        assert output[1]["start_utc"].endswith("+00:00")
        assert output[1]["synced_utc"].endswith("+00:00") and output[1]["offline"] == "True"
    finally:
        work.close()


def test_reconnect_resumes_long_sync_and_rejects_stalled_cursors(tmp_path, monkeypatch):
    work = Workbench(tmp_path)
    entry = _entry()
    uid = entry["id"]
    _register(work.index, entry)
    work.capabilities["local"] = {"features": ["usage"]}
    rows = [_item(entry, i % 2, 10 + 5 * i, [(1, 10 + i, None, None)]) for i in range(7)]
    try:

        def receive(env, op, request):
            assert env == "local" and op == "usage"
            count = len(request["cursor"])
            return dict(_page(rows[count]), more=count < len(rows) - 1)

        monkeypatch.setattr(work, "call", receive)
        assert "syncing" in work.usage(uid)["warnings"]
        assert len(resources.cursor(work.index, uid)) == 4
        work._finish_usage(entry)
        page = work.usage(uid, cache_only=True)
        assert "syncing" not in page["warnings"] and page["offline"]
        assert page["total"]["elapsed"] == 35 and page["total"]["peak_rss"] == 16
        assert len(page["series"]) == 7
        monkeypatch.setattr(work, "call", lambda *args: dict(_page(rows[-1]), more=True))
        assert "sync_error" in work.usage(uid)["warnings"]
    finally:
        work.close()


def test_background_history_sync_does_not_block_the_first_chart_or_export_partial_data(tmp_path, monkeypatch):
    work = Workbench(tmp_path)
    entry = _entry()
    uid = entry["id"]
    _register(work.index, entry)
    work.capabilities["local"] = {"features": ["usage"]}
    started = threading.Event()
    release = threading.Event()

    def receive(env, op, request):
        started.set()
        assert release.wait(timeout=10)
        return _page(_item(entry, 0, 100, [(1, 2, None, None)]))

    monkeypatch.setattr(work, "call", receive)
    try:
        job = work.pool.submit(work._finish_usage, entry)
        assert started.wait(timeout=3)
        view = work.pool.submit(work.usage, uid).result(timeout=3)
        assert "syncing" in view["warnings"] and not view["series"]
        with pytest.raises(ValueError, match="sync"):
            usage.csv_report(view)
        release.set()
        job.result(timeout=3)
        assert work.usage(uid, cache_only=True)["total"]["peak_rss"] == 2
    finally:
        release.set()
        work.close()


def test_ssh_aliases_do_not_evaluate_directives_and_port_is_numeric(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert connections.aliases() == []
    (tmp_path / ".ssh").mkdir()
    (tmp_path / ".ssh/config").write_text(
        'Host server "named" *.net !excluded  # comment\nHOST=server db\nHostName 10.0.0.1\n'
        'Match exec "touch bad"\nInclude untrusted\nHost a? -oProxyCommand=evil\n'
    )
    assert connections.aliases() == ["db", "named", "server"]
    monkeypatch.setattr(connections.shutil, "which", lambda command: "/trusted/ssh")
    profile = {"kind": "ssh", "host": "user@server", "port": 2202}
    command = connections.command(profile)
    assert command[-5:] == ["-p", "2202", "--", "user@server", "matcsg agent"]
    for port in (0, -1, 65536, True, "2 -oSomething"):
        with pytest.raises(ValueError):
            connections.command({**profile, "port": port})


def test_profile_reopens_without_credentials(tmp_path):
    prefs = Preferences(tmp_path)
    assert prefs.first_launch
    profile = prefs.add_host("Cluster", "user@hpc", 2222)
    uid = profile["id"]
    prefs.configure(uid, directory="~/.Structure-search")
    prefs.configure(uid, defaults={"execution": "slurm", "slurm": {"cpus_per_task": 4, "time_limit": "00:12:00"}})
    prefs.update("zh", uid, theme="dark")
    again = Preferences(tmp_path)
    assert not again.first_launch and again.settings["environment"] == uid
    assert again.environments[uid]["defaults"]["slurm"]["cpus_per_task"] == 4
    assert again.environments[uid]["directory"] == "~/.Structure-search"
    assert set(json.loads((tmp_path / "environments.json").read_text())[uid]) == {
        "host",
        "id",
        "kind",
        "name",
        "port",
        "directory",
        "defaults",
    }
    with pytest.raises(ValueError, match="Slurm"):
        prefs.configure(uid, defaults={"execution": "slurm", "slurm": {"gres": "--wrap=touch"}})


def test_report_keeps_request_separate_from_resumed_measurements(tmp_path):
    entry = _entry()
    entry["settings"] = {"slurm": {"cpus_per_task": 4, "gres": "gpu:1"}}
    entry["resources"] = {
        "workers": 8,
        "concurrent": 2,
        "threads": 3,
        "cpus_per_task": 4,
        "gpus_per_task": 1,
        "uses_cuda": True,
    }
    db = Index(tmp_path / "budget.sqlite")
    _register(db, entry)
    first = _item(entry, 0, 100, [(2, 1024, None, None)], status="STOPPED")
    second = _item(entry, 0, 120, [(1, 512, None, None)])
    page = _page(first, second)
    page["resumes"] = [120]
    for _ in range(2):
        resources.insert(db, entry, page)
    cached = resources.read(db, entry["id"])
    result = usage.report(db.entry(entry["id"]), cached)
    assert result["budget"] == entry["resources"]
    assert result["total"]["instances"] == 2
    assert result["total"]["cpu_hours"] == pytest.approx(15 / 3600)
    rows = list(csv.DictReader(io.StringIO(usage.csv_report(result).decode("utf-8-sig"))))
    assert len(rows) == 3
    assert rows[0]["requested_cpus_per_task"] == "4" and rows[0]["requested_gpus_per_task"] == "1"
    assert rows[0]["concurrent_cpu_budget"] == "6"
    assert rows[0]["peak_requested_cpus"] == "8" and rows[0]["peak_requested_gpus"] == "2"
    assert rows[0]["max_concurrent_tasks"] == "2" and rows[0]["configured_workers"] == "8"
    assert rows[0]["allocated_core_hours"] == rows[0]["allocated_gpu_hours"] == rows[0]["busiest_process_sm_pct"] == ""
    assert rows[2]["cpu_core_hours"] == ""
    legacy = usage.report(_entry(), _page())
    assert legacy["budget"] is None
    assert next(csv.DictReader(io.StringIO(usage.csv_report(legacy).decode("utf-8-sig"))))["threads_per_task"] == ""


def test_concurrent_shards_keep_independent_live_samples_and_single_accounting():
    entry = _entry()
    entry["systems"] = ["Si"]
    entry["state"].update(
        status="RUNNING",
        tasks=[
            dict(
                formula="Si",
                status="RUNNING",
                attempted=6,
                converged=4,
                performance={"parts": 2, "active": 2, "steady_hour": 312, "initialization": {"model_hit": 3}},
            )
        ],
    )
    entry["resources"] = {
        "automatic": True,
        "cpu_budget": 3,
        "gpu_budget": 2,
        "threads": 2,
        "concurrent": 2,
        "calibration_cost": {"elapsed": 10, "cpu_hours": 0.025, "gpu_hours": 0.003, "queue_seconds": 20},
    }
    a = _item(entry, 0, 194, [(1, 80, 75, 10)], status="RUNNING")
    b = _item(entry, 0, 195, [(2, 15, 60, 7)], status="RUNNING")
    b["summary"]["part"] = 1
    data = usage.report(entry, _page(a, b))
    assert "interrupted" not in data["warnings"]
    assert data["total"]["current"]["cpu"] == 3
    assert data["total"]["current"]["rss"] == 95
    assert data["total"]["current"]["vram"] == 17
    assert data["total"]["elapsed"] == 6
    rows = list(csv.DictReader(io.StringIO(usage.csv_report(data).decode("utf-8-sig"))))
    assert rows[0]["concurrent_cpu_budget"] == "3"
    assert rows[0]["calibration_seconds"] == "10"
    assert rows[1]["active_workers"] == "2" and rows[1]["model_hits"] == "3"
    entry["state"]["calibration_cost"] = {
        **entry["resources"]["calibration_cost"],
        "allocated_cpu_hours": 0.03,
        "billing_pending": False,
    }
    entry["state"]["tasks"][0]["performance"]["initialization"]["jit_wait_seconds"] = 3.5
    entry["state"]["tasks"][0]["performance"].update(
        by_atoms={"16": {"attempted": 5, "converged": 4, "worker_seconds": 20.0}}, mixed_attempts=1
    )
    entry["state"]["first_available"] = {"verified": "=1+1", "seconds": 5.2}
    billed = usage.report(entry, _page(a, b))
    rows = list(csv.DictReader(io.StringIO(usage.csv_report(billed).decode("utf-8-sig"))))
    assert rows[0]["calibration_core_hours"] == "0.03" and rows[0]["calibration_billing_pending"] == "False"
    assert rows[1]["jit_wait_s"] == "3.5"
    assert rows[1]["calibration_core_hours"] == rows[1]["first_verified_s"] == ""
    assert (rows[0]["first_verified_utc"], rows[0]["first_verified_s"]) == ("'=1+1", "5.2")
    assert json.loads(rows[1]["warm_samples_by_atoms_json"])["16"]["worker_seconds"] == 20
    assert rows[1]["mixed_or_unknown_attempts"] == "1"
    assert "allocated_cpu_hours" not in entry["resources"]["calibration_cost"]
