"""Recovery, grouping and failure boundaries of the rebuildable SQLite index."""

import base64
import io
import json
import sqlite3
from uuid import uuid4
from zipfile import ZipFile

import pytest
from cryox_client.api.models import Export
from cryox_client.cache import Index
from cryox_client.export import archive
from cryox_client.workbench import Workbench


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
