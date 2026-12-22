"""Recovery, grouping and failure boundaries of the rebuildable SQLite index."""

import base64
import io
import json
import sqlite3
from uuid import uuid4
from zipfile import ZipFile

import pytest
from matcsg_client.api.models import Export
from matcsg_client.cache import Index
from matcsg_client.export import archive
from matcsg_client.workbench import Workbench


def _item(i, *, composition="Si", energy=-5.0, status="CONVERGED", task="one"):
    return {
        "task": task,
        "attempt": i,
        "candidate": f"c{i}",
        "atoms": 1,
        "composition": composition,
        "enthalpy": energy,
        "status": status,
        "initial": True,
        "result": True,
        "trajectory": False,
        "committed": "2026-12-16T10:00:00+00:00",
        "checksum": str(i).zfill(64),
    }


def _entry():
    return {"id": uuid4().hex, "config_hash": "hash", "run_id": "run-1", "imported": False}


def _page(*rows, more=False):
    return {"rows": list(rows), "more": more, "cursor": {"one": {"attempt": len(rows)}}}


def test_independent_rankings_inclusive_window_and_pagination(tmp_path):
    db = Index(tmp_path / "cache.sqlite3")
    first, other = _entry(), _entry()
    uid = first["id"]
    db.register("a", first)
    db.register("a", first)
    with pytest.raises(ValueError, match="collision"):
        db.register("b", first)
    with pytest.raises(ValueError, match="collision"):
        db.register("a", {**first, "run_id": "changed"})
    db.register("a", other)
    db.insert(other["id"], _page(_item(1, energy=-1000)))
    db.insert(
        uid,
        _page(
            _item(1),
            _item(2, energy=-4.995),
            _item(3, energy=-4.9949),
            _item(4, energy=-5),
            _item(5, energy=-200, status="NONCONVERGED"),
            _item(6, energy=-300, composition="Ge"),
            _item(7, energy=-50, task="two"),
            _item(8, status="INVALID", energy=None),
        ),
    )
    result = db.results(uid, "one", "Si", window=5)
    assert result["count"] == 3 and result["minimum"] == -5
    assert [row["candidate"] for row in result["rows"]] == ["c1", "c4", "c2"]
    assert result["rows"][-1]["delta"] == pytest.approx(5)
    assert result["insufficient"] and result["converged"] == 4
    assert sum(b["count"] for b in result["bins"]) == 4
    assert db.results(uid, "one", "Si", top_n=3, limit=2, offset=2)["rows"] == result["rows"][2:]
    assert db.results(uid, "one", "Si", top_n=1, offset=1)["rows"] == []
    assert db.results(uid, "one", "Si", view="NONCONVERGED")["rows"][0]["delta"] is None
    assert db.results(uid, "one", "Si", view="all")["count"] == 6
    assert db.results(uid, "one", "Si", window=0)["count"] == 2
    assert db.results(uid, "one", "Unknown")["insufficient"]
    assert len(db.summary(uid)) == 3
    with pytest.raises(ValueError):
        db.results(uid, "one", "Si", view="arbitrary")
    assert db.results(uid, "one' OR 1=1", "Si")["count"] == 0


def test_cursor_advances_only_after_transaction_and_visible_artifacts(tmp_path):
    db = Index(tmp_path / "cache.sqlite3")
    entry = _entry()
    uid = entry["id"]
    db.register("a", entry)
    db.status(uid, {"tasks": [{"attempted": 2}]})
    with pytest.raises(sqlite3.IntegrityError):
        db.insert(uid, _page(_item(1), _item(2, composition=None)))
    assert not db.summary(uid) and not db.cursor(uid) and db.entry(uid)["incomplete"]
    db.insert(uid, _page(_item(1)))
    assert db.entry(uid)["incomplete"]
    db.insert(uid, {**_page(_item(1), _item(2)), "retry": True})
    assert db.entry(uid)["incomplete"]
    db.insert(uid, _page(_item(1), _item(2)))
    assert not db.entry(uid)["incomplete"]
    assert db.summary(uid)[0]["attempted"] == 2
    db.reset(uid)
    assert db.entry(uid)["incomplete"] and not db.cursor(uid)


def test_failed_candidates_keep_reasons_and_conflicting_pages_roll_back(tmp_path):
    db = Index(tmp_path / "cache.sqlite3")
    entry = _entry()
    uid = entry["id"]
    db.register("a", entry)
    row = {**_item(1, energy=None, status="INVALID"), "reason": "RES missing convergence flag"}
    db.insert(uid, _page(row))
    stored = db.results(uid, "one", "Si", view="INVALID")["rows"][0]
    assert stored["reason"] == db.candidate(stored["id"])["reason"] == row["reason"]
    before = db.cursor(uid)
    with pytest.raises(ValueError, match="Conflicting candidate"):
        db.insert(uid, _page(_item(2), {**row, "checksum": "conflict"}))
    assert db.cursor(uid) == before
    assert db.results(uid, "one", "Si")["count"] == 0
    db.reset(uid)
    with db.connection() as connection:
        assert not connection.execute("SELECT * FROM candidate_issue").fetchall()


def test_damaged_cache_is_quarantined_without_affecting_templates(tmp_path):
    path = tmp_path / "cache.sqlite3"
    path.write_bytes(b"irrecoverable example")
    (tmp_path / "templates.json").write_text('{"Si":{}}')
    work = Workbench(tmp_path)
    try:
        assert work.index.list() == []
        assert work.preferences.templates == {"Si": {}}
        assert next(tmp_path.glob("damaged-*.sqlite3")).read_bytes() == b"irrecoverable example"
    finally:
        work.close()


class AgentStub:
    """Simulate two protocol pages and an offline machine, never launch a process."""

    def __init__(self, entry):
        self.entry = entry
        self.connected = True
        self.corrupt = False
        self.events = []

    def close(self):
        self.connected = False

    def call(self, op, data):
        if not self.connected:
            raise ConnectionError("private TRACE-DATA")
        if op == "list":
            return [self.entry]
        if op == "status":
            return {"status": "DONE", "updated": "snapshot", "tasks": [{"attempted": 2}]}
        if op == "records":
            return _page(_item(2)) if data["cursor"] else _page(_item(1), more=True)
        if op == "export":
            result = []
            for pick in data["items"]:
                row = _item(pick["attempt"])
                if self.corrupt:
                    row["checksum"] = "different"
                result.append({"row": row, "files": {"cell": base64.b64encode(b"verified").decode()}})
            return result
        if op in {"compare", "stage", "structure", "logs", "stop", "resume"}:
            self.events.append(op)
            return data
        raise AssertionError(op)


def test_background_sync_reconnect_read_only_and_verified_export(tmp_path):
    work = Workbench(tmp_path)
    entry = _entry()
    entry.update(mode="replay", settings={"replay": "a" * 32, "stage": "b" * 32}, generator="airss")
    uid = entry["id"]
    host = work.preferences.add_host("Cluster", "cluster")["id"]
    agent = AgentStub(entry)
    work.sessions[host] = agent
    try:
        assert work.restore(host) == 1
        work.refresh(uid)
        work.tasks[uid].result(timeout=10)
        assert not work.index.entry(uid)["incomplete"]
        result = work.index.results(uid, "one", "Si")
        assert result["count"] == 2
        cid = result["rows"][0]["id"]
        assert work.structure(cid, None)["pick"]["attempt"] == 1
        assert work.selection(uid, [cid], reference="ref")["reference"] == "ref"
        assert work.selection(uid, [cid], stage=True)["items"][0]["task"] == "one"
        assert work.logs(uid, "one", "events", 100)["offset"] == 100
        with (
            archive(work, uid, Export(formats=["csv", "cell"])) as stream,
            ZipFile(io.BytesIO(stream.read())) as bundle,
        ):
            assert bundle.read("structures/000002.cell") == b"verified"
            provenance = json.loads(bundle.read("provenance.json"))
            assert provenance["run_id"] == entry["run_id"]
            assert provenance["source_experiment"] == "a" * 32 and provenance["source_stage"] == "b" * 32
            assert provenance["generator"] is None
        agent.corrupt = True
        with pytest.raises(ValueError, match="Stale"):
            archive(work, uid, Export(formats=["csv"]))
        agent.connected = False
        with pytest.raises(ConnectionError):
            work.refresh(uid)
        assert host in work.offline
        assert "TRACE-DATA" not in json.dumps(work.diagnostics.preview())
        assert work.index.entry(uid)["state"]["updated"] == "snapshot"
        assert work.index.results(uid, "one", "Si")["count"] == 2
        agent.connected = True
        assert work.restore(host) == 1 and host not in work.offline
        work.reset(uid, False)
        assert not work.index.summary(uid)
        with pytest.raises(ValueError, match="incomplete"):
            archive(work, uid, Export(formats=["csv"]))
        work.reset(uid, True)
        agent.entry["imported"] = True
        assert work.restore(host) == 1
        with pytest.raises(ValueError, match="read-only"):
            work.action(uid, "stop", uuid4().hex)
        assert "stop" not in agent.events
    finally:
        work.close()


def test_export_window_is_an_isolated_snapshot_while_new_commits_arrive(tmp_path):
    index = Index(tmp_path / "cache.sqlite3")
    entry = _entry()
    uid = entry["id"]
    index.register("local", entry)
    index.insert(
        uid,
        _page(
            _item(1),
            _item(2, energy=-4.995),
            _item(3, energy=-4.994),
            _item(4, status="NONCONVERGED", energy=-50),
            _item(5, composition="Zn", energy=-2),
        ),
    )
    options = Export(formats=["csv"], top_n=2, window=5)
    snapshot = index.export_rows(uid, options)
    assert next(snapshot)["attempt"] == 1
    index.insert(uid, _page(_item(6, energy=-100)))
    assert [r["attempt"] for r in snapshot] == [2, 5]
    assert [r["attempt"] for r in index.export_rows(uid, options)] == [6, 5]
    generated = Export(formats=["cell"], view="GENERATED")
    assert list(index.export_rows(uid, generated)) == []
    assert len(list(index.export_rows(uid, Export(formats=["csv"], view="all")))) == 6


def test_restore_reports_skipped_entries_and_collisions(tmp_path, monkeypatch):
    with_entries = [_entry(), _entry()]
    work = Workbench(tmp_path)
    skipped = [{"id": "broken", "reason": "FileNotFoundError"}]
    monkeypatch.setattr(work, "call", lambda *_: {"entries": with_entries, "skipped": skipped})
    try:
        work.index.register("elsewhere", with_entries[0])
        restore = work.restore("local", report=True)
        assert restore["count"] == 1 and len(restore["skipped"]) == 2
        assert work.index.entry(with_entries[1]["id"])["environment"] == "local"
    finally:
        work.close()


@pytest.mark.parametrize("records_first", [True, False])
def test_first_structure_is_available_across_out_of_order_notifications(tmp_path, records_first):
    db = Index(tmp_path / "cache.sqlite3")
    entry = _entry()
    uid = entry["id"]
    db.register("local", entry)
    row = _item(7)
    first = {key: row[key] for key in ("task", "attempt", "committed")}
    state = dict(tasks=[dict(attempted=1, performance=dict(first=first))])
    db.status(uid, dict(tasks=[]))
    if records_first:
        db.insert(uid, _page(row))
    db.status(uid, state)
    if not records_first:
        db.insert(uid, _page(row))
    ready = db.entry(uid)["state"]["first_available"]
    assert db.candidate(ready["id"])["attempt"] == 7
    db.insert(uid, _page({**row, "first": True}))
    db.status(uid, state)
    assert db.entry(uid)["state"]["first_available"] == ready
    db.reset(uid)
    db.status(uid, state)
    assert "first_available" not in db.entry(uid)["state"]
    db.insert(uid, _page({**row, "committed": "wrong"}))
    assert "first_available" not in db.entry(uid)["state"]


def test_priority_page_can_arrive_before_the_worker_checkpoint(tmp_path):
    db = Index(tmp_path / "cache.sqlite3")
    entry = _entry()
    uid = entry["id"]
    db.register("local", entry)
    state = dict(tasks=[dict(attempted=0, performance=dict(first=None))])
    db.status(uid, state)
    row = {**_item(8), "first": True, "verified": "2026-12-16T10:00:01+00:00", "seconds": 5.7}
    db.insert(uid, _page(row))
    db.status(uid, state)
    available = db.entry(uid)["state"]["first_available"]
    assert available["attempt"] == 8 and available["seconds"] == 5.7
    assert available["verified"] == row["verified"]


def test_recycle_batch_and_stable_position_survive_local_rebuild(tmp_path):
    path = tmp_path / "cache.sqlite3"
    db = Index(path)
    first, other, running = _entry(), _entry(), _entry()
    uid = first["id"]
    for entry in (first, other, running):
        db.register("a", {**entry, "name": "Identical display name"})
        status = "RUNNING" if entry == running else "DONE"
        db.status(entry["id"], {"status": status, "tasks": [{"status": status, "attempted": 1}]})
    row = _item(1)
    db.insert(uid, _page(row))
    position = {
        "task": "one",
        "composition": "Si",
        "tab": "viewer",
        "offset": 25,
        "selection": {k: row[k] for k in ("task", "attempt", "checksum")},
    }
    db.save_view(uid, position)
    old = db.view(uid)["candidate_id"]
    assert old
    for state in ("RUNNING", "PENDING", "UNKNOWN"):
        db.status(running["id"], {"status": state, "tasks": []})
        with pytest.raises(ValueError):
            db.move("a", [uid, running["id"]], restore=False)
        assert not db.trash(uid)
    for details in (
        {"tasks": [{"status": "UNKNOWN"}]},
        {"tasks": [{"status": "DONE", "job_id": "42_3", "scheduler_state": "RUNNING"}]},
        {"tasks": [{"status": "DONE", "job_id": "42_3"}]},
        {"tasks": [{"status": "DONE"}], "execution_pending": True},
        {"tasks": [], "scheduler_errors": ["queue offline"]},
    ):
        db.status(running["id"], {"status": "DONE", **details})
        with pytest.raises(ValueError):
            db.move("a", [uid, running["id"]], restore=False)
        assert not db.trash(uid)
    with pytest.raises(ValueError):
        db.move("b", [uid], restore=False)
    ids = [uid, other["id"]]
    db.move("a", ids, restore=False)
    db = Index(path)
    db.register("a", first)
    assert {e["id"] for e in db.list(trashed=True)} == set(ids)
    assert [e["id"] for e in db.list(trashed=False)] == [running["id"]]
    db.move("a", ids, restore=True)
    assert db.view(uid) == {"view": position, "candidate_id": old, "incomplete": False}
    db.reset(uid)
    assert db.view(uid) == {"view": position, "candidate_id": None, "incomplete": True}
    db.insert(uid, _page(row))
    matched = db.view(uid)["candidate_id"]
    assert matched and matched != old
    db.reset(uid)
    db.insert(uid, _page({**row, "checksum": "changed"}))
    assert db.view(uid) == {"view": position, "candidate_id": None, "incomplete": False}
    db.reset(uid, forget=True)
    db.register("a", first)
    assert not db.view(uid)["view"]


def test_grouped_archive_preserves_identity_and_checks_paths(tmp_path, monkeypatch):
    import csv

    work = Workbench(tmp_path)
    entry = _entry()
    uid = entry["id"]
    work.index.register("site", entry)
    rows = [
        _item(1, task="Fe-O", composition="Fe2O3"),
        _item(2, task="Fe-O", composition="FeO"),
        _item(1, task="Si", composition="Si"),
    ]
    work.index.insert(uid, _page(*rows))

    def verified(environment, op, data):
        assert op == "export" and environment == "site"
        return [{"row": row, "files": {"cell": base64.b64encode(b"verified").decode()}} for row in rows]

    monkeypatch.setattr(work, "call", verified)
    options = Export(formats=["csv", "cell"], layout="grouped")
    try:
        with archive(work, uid, options) as stream, ZipFile(stream) as bundle:
            assert json.loads(bundle.read("provenance.json"))["layout"] == "grouped"
            table = list(csv.DictReader(io.StringIO(bundle.read("candidates.csv").decode("utf-8-sig"))))
            assert [r["file_stem"] for r in table] == [
                "structures/Fe-O/Fe2O3/000001",
                "structures/Fe-O/FeO/000002",
                "structures/Si/000003",
            ]
            assert all(bundle.read(r["file_stem"] + ".cell") == b"verified" for r in table)
        work.index.reset(uid)
        rows[:] = [_item(1, composition="../shared")]
        work.index.insert(uid, _page(*rows))
        with pytest.raises(ValueError, match="Invalid task"):
            archive(work, uid, options)
    finally:
        work.close()


def test_recover_lost_permanent_deletion_reply(tmp_path, monkeypatch):
    work = Workbench(tmp_path)
    entry = {**_entry(), "experiment_dir": "/example/one", "name": "Experiment"}
    uid = entry["id"]
    confirmed = {"name": entry["name"], "request_id": uuid4().hex, "token": "a" * 64}
    calls = []

    def remote(environment, op, data):
        calls.append(op)
        assert environment == "a" and "path" not in data
        if op == "purge_preview":
            return {**data, **confirmed, "directory": entry["experiment_dir"]}
        if op == "purge":
            raise ConnectionError("Simulated lost reply")
        assert op == "purge_status" and data["request_id"] == confirmed["request_id"]
        return {**data, "state": "deleted"}

    try:
        work.index.register("a", entry)
        work.index.status(uid, {"status": "DONE", "tasks": []})
        monkeypatch.setattr(work, "call", remote)
        with pytest.raises(ValueError, match="recycled"):
            work.purge(uid, "purge_preview")
        work.move("a", [uid], restore=False)
        work.capabilities["a"] = {"features": ["auto_optimize"]}
        request = {"id": uuid4().hex, "settings": {"replay": uid}}
        with pytest.raises(ValueError, match="Restore the source"):
            work.calibration("a", "calibration_start", request)
        with pytest.raises(ValueError, match="Restore the source"):
            work.submit("a", "validate", request)
        with pytest.raises(ValueError, match="upgrade"):
            work.purge(uid, "purge_preview")
        work.capabilities["a"] = {"features": ["purge_experiment"]}
        work.purge(uid, "purge_preview")
        with pytest.raises(ValueError, match="name"):
            work.purge(uid, "purge", {**confirmed, "name": "wrong"})
        with pytest.raises(ConnectionError):
            work.purge(uid, "purge", confirmed)
        with pytest.raises(ValueError):
            work.move("a", [uid], restore=True)
        with pytest.raises(RuntimeError):
            work.reset(uid, True)
        assert work.index.trash(uid)["purge_request"] == confirmed["request_id"]
    finally:
        work.close()
    reconnected = Workbench(tmp_path)
    try:
        reconnected.capabilities["a"] = {"features": ["purge_experiment"]}
        monkeypatch.setattr(reconnected, "call", remote)
        assert reconnected.purge(uid, "purge_status")["state"] == "deleted"
        assert not reconnected.index.list()
        assert calls == ["purge_preview", "purge", "purge_status"]
    finally:
        reconnected.close()


def test_upgrade_task_failures_from_legacy_index_and_legacy_agent(tmp_path, monkeypatch):
    """Original SQLite indices and old agents used the task ID as a fallback formula."""
    work = Workbench(tmp_path)
    path = work.index.path
    task = {**_entry(), "task_run": True}
    ordinary = {**_entry(), "task_run": False}
    failed = {**_item(1, task="A", composition="A", energy=None, status="GENERATION_FAILED"), "atoms": None}
    try:
        for entry in (ordinary, task):
            work.index.register("site", entry)
            work.index.insert(entry["id"], _page(failed))
        uid = task["id"]
        with work.index.connection() as connection:
            connection.executescript(
                """DROP TABLE experiment_view;
                DROP TABLE experiment_trash;
                UPDATE candidate SET composition=task;
                PRAGMA user_version=0;"""
            )
        work.index = Index(path)
        assert len(work.index.list(trashed=False)) == 2
        assert work.index.summary(ordinary["id"])[0]["composition"] == "A"
        assert work.index.summary(uid)[0]["composition"] == "unclassified"
        work.index.insert(uid, _page({**failed, "attempt": 2}))
        assert work.index.summary(uid)[0]["generation_failed"] == 2
        monkeypatch.setattr(
            work, "call", lambda *args: [{"row": {**failed, "attempt": n}, "files": {}} for n in (1, 2)]
        )
        with (
            archive(work, uid, Export(layout="grouped", view="all", formats=["csv"])) as stream,
            ZipFile(stream) as bundle,
        ):
            assert b"structures/A/unclassified/000002" in bundle.read("candidates.csv")
        work.index.reset(uid)
        work.index.insert(uid, _page(_item(1, task="Si")))
        monkeypatch.setattr(work, "call", lambda *args: [{"row": _item(1, task="Si"), "files": {}}])
        with archive(work, uid, Export(layout="grouped", formats=["csv"])) as stream, ZipFile(stream) as bundle:
            assert b"structures/Si/Si/000001" in bundle.read("candidates.csv")
    finally:
        work.close()


def test_live_rank_changes_keep_the_same_candidate_on_the_right_page(tmp_path):
    db = Index(tmp_path / "cache.sqlite3")
    entry = _entry()
    uid = entry["id"]
    db.register("a", entry)
    db.insert(uid, _page(_item(2), _item(3), _item(1, task="other", energy=-10)))
    anchor = db.results(uid, "one", "Si")["rows"][1]["id"]
    db.insert(uid, _page(_item(1, energy=-6), _item(4, composition="FeO", energy=-20)))
    for view in ("ranked", "all", "CONVERGED"):
        page = db.results(uid, "one", "Si", view=view, limit=2, anchor=anchor)
        assert page["offset"] == 2 and [r["id"] for r in page["rows"]] == [anchor]
    assert db.results(uid, "one", "Si", limit=2, anchor=anchor, top_n=2)["offset"] == 0
    assert db.results(uid, "one", "Si", limit=2, anchor=anchor, window=5)["count"] == 1
    assert db.results(uid, "other", "Si", limit=2, anchor=anchor)["offset"] == 0


def test_recycle_and_forget_cannot_hide_a_concurrent_resume(tmp_path, monkeypatch):
    work = Workbench(tmp_path)
    entry = _entry()
    uid = entry["id"]

    def concurrent(environment, op, data):
        assert environment == "a" and op == "resume"
        with pytest.raises(RuntimeError, match="control request"):
            work.move("a", [uid], restore=False)
        with pytest.raises(RuntimeError, match="control request"):
            work.reset(uid, forget=True)
        raise ConnectionError("lost acknowledgement")

    try:
        work.index.register("a", entry)
        work.index.status(uid, {"status": "STOPPED", "tasks": []})
        monkeypatch.setattr(work, "call", concurrent)
        with pytest.raises(ConnectionError):
            work.action(uid, "resume", uuid4().hex)
        assert not work.index.trash(uid)
        assert uid not in work.controlling
        assert work.index.entry(uid)["state"]["status"] == "UNKNOWN"
        with pytest.raises(ValueError, match="Only completed"):
            work.move("a", [uid], restore=False)
    finally:
        work.close()
