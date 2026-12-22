"""Rebuildable candidate index and last-known experiment state, backed by local SQLite."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

SCHEMA = """
CREATE TABLE IF NOT EXISTS experiment (
    id TEXT PRIMARY KEY, environment TEXT NOT NULL, entry TEXT NOT NULL,
    state TEXT, cursor TEXT NOT NULL DEFAULT '{}', incomplete INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS experiment_view (
    experiment TEXT PRIMARY KEY REFERENCES experiment(id) ON DELETE CASCADE,
    view TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS experiment_trash (
    experiment TEXT PRIMARY KEY REFERENCES experiment(id) ON DELETE CASCADE,
    trashed_at TEXT NOT NULL, purge_request TEXT
);
CREATE TABLE IF NOT EXISTS candidate (
    id TEXT PRIMARY KEY, experiment TEXT NOT NULL REFERENCES experiment(id) ON DELETE CASCADE,
    task TEXT NOT NULL, composition TEXT NOT NULL, attempt INTEGER NOT NULL, candidate TEXT NOT NULL,
    status TEXT NOT NULL, enthalpy REAL, atoms INTEGER, committed TEXT, checksum TEXT NOT NULL,
    trajectory INTEGER NOT NULL, initial INTEGER NOT NULL, result INTEGER NOT NULL,
    UNIQUE(experiment, task, attempt)
);
CREATE INDEX IF NOT EXISTS ranking ON candidate(experiment,task,composition,status,enthalpy,candidate,attempt);
CREATE TABLE IF NOT EXISTS candidate_issue (
    id TEXT PRIMARY KEY REFERENCES candidate(id) ON DELETE CASCADE, reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS resource_sync (
    experiment TEXT PRIMARY KEY REFERENCES experiment(id) ON DELETE CASCADE, metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS resource_instance (
    experiment TEXT NOT NULL REFERENCES resource_sync(experiment) ON DELETE CASCADE,
    task INTEGER NOT NULL, instance TEXT NOT NULL, summary TEXT NOT NULL, cursor TEXT NOT NULL,
    PRIMARY KEY(experiment, task, instance)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS resource_sample (
    experiment TEXT NOT NULL, task INTEGER NOT NULL, instance TEXT NOT NULL, seq INTEGER NOT NULL,
    point TEXT NOT NULL, minute INTEGER NOT NULL, first_bucket INTEGER NOT NULL, last_bucket INTEGER NOT NULL,
    PRIMARY KEY(experiment, task, instance, seq),
    FOREIGN KEY(experiment, task, instance) REFERENCES resource_instance(experiment, task, instance) ON DELETE CASCADE
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS sample_time ON resource_sample(experiment,first_bucket,last_bucket);
CREATE TABLE IF NOT EXISTS resource_minute (
    experiment TEXT NOT NULL REFERENCES resource_sync(experiment) ON DELETE CASCADE,
    task INTEGER NOT NULL, bucket INTEGER NOT NULL, sampled REAL, gpu_seconds REAL,
    sm_integral REAL, peak_rss INTEGER, peak_vram INTEGER, series TEXT,
    PRIMARY KEY(experiment, task, bucket)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS pending_minutes ON resource_minute(experiment,bucket) WHERE task=-1 AND series IS NULL;
CREATE INDEX IF NOT EXISTS minute_time ON resource_minute(experiment,bucket);
"""

_TERMINAL = {"DONE", "FAILED", "STOPPED"}
_FINAL_JOB_STATES = {
    "CANCELLED",
    "COMPLETED",
    "FAILED",
    "NODE_FAIL",
    "OUT_OF_MEMORY",
    "TIMEOUT",
    "BOOT_FAIL",
    "DEADLINE",
    "PREEMPTED",
    "REVOKED",
}


def _can_recycle(state: dict) -> bool:
    """Do not hide a run if a worker or the scheduler still has unresolved work."""
    if state.get("status") not in _TERMINAL or state.get("scheduler_errors") or state.get("execution_pending"):
        return False
    return all(
        task.get("status") in _TERMINAL and (not task.get("job_id") or task.get("scheduler_state") in _FINAL_JOB_STATES)
        for task in state.get("tasks", ())
    )


def normalized_candidate(row: dict, task_run: bool) -> dict:
    """Keep legacy task IDs from appearing as chemical compositions after a failed generation."""
    if (
        task_run
        and row["composition"] == row["task"]
        and row["atoms"] is None
        and row["status"] in {"INVALID", "GENERATION_FAILED"}
    ):
        return {**row, "composition": "unclassified"}
    return row


def _upgrade(db: sqlite3.Connection) -> None:
    """Apply once to old local indices. Original records and their checksums are immutable."""
    db.executescript(SCHEMA)
    if db.execute("PRAGMA user_version").fetchone()[0] == 0:
        db.execute(
            """UPDATE candidate SET composition='unclassified'
            WHERE status IN ('INVALID','GENERATION_FAILED') AND atoms IS NULL AND composition=task
            AND experiment IN (SELECT id FROM experiment WHERE json_extract(entry,'$.task_run')=1)"""
        )
        db.execute("PRAGMA user_version=1")


def _anchor_page(db, params, cid, count, ranked):
    """Follow the same candidate when incoming records move it across a page boundary."""
    row = db.execute(
        """SELECT attempt, enthalpy, candidate FROM candidate WHERE id=:id AND experiment=:uid
        AND task=:task AND composition=:formula AND (:state='all' OR status=:state)
        AND (:ceiling IS NULL OR enthalpy<=:ceiling)""",
        {**params, "id": cid},
    ).fetchone()
    if not row:
        return params["offset"]
    if ranked:
        before = db.execute(
            """SELECT COUNT(*) FROM candidate WHERE experiment=:uid AND task=:task AND composition=:formula
            AND status='CONVERGED' AND (enthalpy,candidate,attempt)<(:enthalpy,:candidate,:attempt)""",
            {**params, **row},
        )
    else:
        before = db.execute(
            """SELECT COUNT(*) FROM candidate WHERE experiment=:uid AND task=:task AND composition=:formula
            AND (:state='all' OR status=:state) AND attempt<:attempt""",
            {**params, "attempt": row["attempt"]},
        )
    index = before.fetchone()[0]
    return index - index % params["limit"] if index < count else params["offset"]


class Index:
    """Local index only. Original manifests and structures never depend on this database."""

    def __init__(self, path: Path):
        self.path = path
        self.quick_check_ns = 0
        try:
            with self.connection() as db:
                start = time.perf_counter_ns()
                try:
                    result = db.execute("PRAGMA quick_check").fetchone()[0]
                finally:
                    self.quick_check_ns = time.perf_counter_ns() - start
                if result != "ok":
                    raise sqlite3.DatabaseError("Index is corrupt")
                _upgrade(db)
        except sqlite3.DatabaseError as error:
            if isinstance(error, sqlite3.OperationalError) or not path.exists():
                raise
            path.rename(path.with_name(f"damaged-{uuid4().hex}.sqlite3"))
            with self.connection() as db:
                _upgrade(db)

    @contextmanager
    def connection(self):
        """Use a short per-request transaction across FastAPI worker threads."""
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db
        finally:
            db.close()

    def register(self, environment, entry):
        """Preserve the sync position when an idempotent request is acknowledged twice."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT environment,entry FROM experiment WHERE id=?", (entry["id"],)).fetchone()
            if old:
                stored = json.loads(old["entry"])
                fields = ("config_hash", "run_id", "run_dir", "imported")
                if old["environment"] != environment or any(stored.get(k) != entry.get(k) for k in fields):
                    raise ValueError("Experiment identity collision")
                return
            db.execute(
                "INSERT INTO experiment(id, environment, entry) VALUES (?,?,?)",
                (entry["id"], environment, json.dumps(entry)),
            )

    @staticmethod
    def _entry(row):
        if not row:
            raise KeyError("Unknown experiment")
        return {
            **json.loads(row["entry"]),
            "environment": row["environment"],
            "state": json.loads(row["state"]) if row["state"] else None,
            "incomplete": bool(row["incomplete"]),
        }

    def entry(self, uid):
        with self.connection() as db:
            return self._entry(db.execute("SELECT * FROM experiment WHERE id=?", (uid,)).fetchone())

    def list(self, *, trashed: bool | None = None):
        """Return all registrations internally, or a single side of the local bin for the UI."""
        with self.connection() as db:
            return [
                {
                    **self._entry(row),
                    **(
                        {"trashed_at": row["trashed_at"], "purge_request": row["purge_request"]}
                        if row["trashed_at"]
                        else {}
                    ),
                }
                for row in db.execute(
                    """SELECT e.*, t.trashed_at, t.purge_request FROM experiment e
                    LEFT JOIN experiment_trash t ON e.id=t.experiment
                    WHERE ? IS NULL OR (t.experiment IS NOT NULL)=? ORDER BY e.rowid DESC""",
                    (trashed, trashed),
                )
            ]

    def move(self, environment: str, ids: list[str], *, restore: bool):
        """Move the whole selection or roll it back, including on a concurrent state change."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            stamp = datetime.now(UTC).isoformat()
            for uid in dict.fromkeys(ids):
                if restore:
                    result = db.execute(
                        """DELETE FROM experiment_trash WHERE experiment=? AND purge_request IS NULL
                        AND experiment IN (SELECT id FROM experiment WHERE environment=?)""",
                        (uid, environment),
                    )
                    if not result.rowcount:
                        raise ValueError("Refresh the recycle bin and check deletion status")
                else:
                    row = db.execute(
                        """SELECT state FROM experiment WHERE id=? AND environment=?
                        AND NOT EXISTS(SELECT 1 FROM experiment_trash WHERE experiment=?)""",
                        (uid, environment, uid),
                    ).fetchone()
                    if not row or not _can_recycle(json.loads(row["state"] or "{}")):
                        raise ValueError("Only completed, failed or stopped experiments can be moved")
                    db.execute("INSERT INTO experiment_trash(experiment,trashed_at) VALUES(?,?)", (uid, stamp))

    def trash(self, uid: str):
        with self.connection() as db:
            row = db.execute("SELECT * FROM experiment_trash WHERE experiment=?", (uid,)).fetchone()
            return dict(row) if row else None

    def mark_purge(self, uid: str, request_id: str | None):
        """Keep the local record recoverable while the remote outcome is uncertain."""
        with self.connection() as db:
            result = db.execute("UPDATE experiment_trash SET purge_request=? WHERE experiment=?", (request_id, uid))
            if not result.rowcount:
                raise ValueError("Permanent deletion requires a recycled experiment")

    def save_view(self, uid: str, view: dict):
        """Persist a stable candidate reference and filters across reindex and restart."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            entry = db.execute("SELECT environment FROM experiment WHERE id=?", (uid,)).fetchone()
            if not entry:
                raise KeyError("Unknown experiment")
            if view.get("selection") and view["selection"]["task"] != view["task"]:
                raise ValueError("Selection belongs to another task")
            db.execute(
                """INSERT INTO experiment_view VALUES(?,?) ON CONFLICT(experiment) DO UPDATE SET view=excluded.view""",
                (uid, json.dumps(view, allow_nan=False)),
            )

    def view(self, uid: str):
        """Resolve a saved position against the current local index, never by row ID."""
        with self.connection() as db:
            row = db.execute(
                """SELECT e.incomplete, v.view FROM experiment e LEFT JOIN experiment_view v ON v.experiment=e.id
                WHERE e.id=?""",
                (uid,),
            ).fetchone()
            if not row:
                raise KeyError("Unknown experiment")
            view = json.loads(row["view"]) if row["view"] else None
            candidate = None
            if view and (selection := view.get("selection")):
                candidate = db.execute(
                    """SELECT id FROM candidate WHERE experiment=? AND task=? AND composition=?
                    AND attempt=? AND checksum=?""",
                    (uid, selection["task"], view["composition"], selection["attempt"], selection["checksum"]),
                ).fetchone()
            return {
                "view": view,
                "candidate_id": candidate["id"] if candidate else None,
                "incomplete": bool(row["incomplete"]),
            }

    def reset(self, uid, *, forget=False):
        """Forget only local rows. Reconnecting to a computing environment can rebuild them."""
        with self.connection() as db:
            if forget:
                db.execute("DELETE FROM experiment WHERE id=?", (uid,))
            else:
                db.execute("DELETE FROM candidate WHERE experiment=?", (uid,))
                db.execute("DELETE FROM resource_sync WHERE experiment=?", (uid,))
                row = db.execute("SELECT state FROM experiment WHERE id=?", (uid,)).fetchone()
                if row and row[0]:
                    state = json.loads(row[0])
                    state.pop("first_available", None)
                    db.execute("UPDATE experiment SET state=? WHERE id=?", (json.dumps(state), uid))
                db.execute("UPDATE experiment SET cursor='{}',incomplete=1 WHERE id=?", (uid,))

    @staticmethod
    def _first_available(db, uid, state, notified=None):
        """Join the first verified commit to its local row, whichever arrived first."""
        first = next(
            (p["first"] for task in state["tasks"] if (p := task.get("performance")) and p.get("first")),
            notified,
        )
        if not first:
            return None
        candidate = db.execute(
            """SELECT id FROM candidate WHERE experiment=? AND task=? AND attempt=?
            AND committed=? AND status='CONVERGED' AND result=1""",
            (uid, first["task"], first["attempt"], first["committed"]),
        ).fetchone()
        if candidate:
            return dict(
                id=candidate["id"],
                task=first["task"],
                attempt=first["attempt"],
                seconds=first.get("seconds"),
                verified=first.get("verified"),
                indexed=datetime.now(UTC).isoformat(),
                committed=first["committed"],
            )
        return None

    def status(self, uid, state):
        attempted = sum(task.get("attempted", 0) for task in state["tasks"])
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("SELECT state FROM experiment WHERE id=?", (uid,)).fetchone()
            first = json.loads(previous[0]).get("first_available") if previous and previous[0] else None
            available = first or self._first_available(db, uid, state)
            if available:
                state = {**state, "first_available": available}
            db.execute(
                """UPDATE experiment SET state=?, incomplete = incomplete OR
                (SELECT COUNT(*) FROM candidate WHERE experiment=?) <> ? WHERE id=?""",
                (json.dumps(state), uid, attempted, uid),
            )

    def cursor(self, uid):
        with self.connection() as db:
            return json.loads(db.execute("SELECT cursor FROM experiment WHERE id=?", (uid,)).fetchone()[0])

    def insert(self, uid, page):
        """Commit a page and its cursor together; never acknowledge a partial insert."""
        with self.connection() as db:
            entry = db.execute("SELECT entry FROM experiment WHERE id=?", (uid,)).fetchone()
            if not entry:
                raise KeyError("Unknown experiment")
            task_run = bool(json.loads(entry[0]).get("task_run"))
            inserted = db.executemany(
                """INSERT INTO candidate VALUES
                (:id,:experiment,:task,:composition,:attempt,:candidate,:status,:enthalpy,:atoms,:committed,
                 :checksum,:trajectory,:initial,:result)
                ON CONFLICT(experiment,task,attempt) DO NOTHING""",
                ({**normalized_candidate(row, task_run), "id": uuid4().hex, "experiment": uid} for row in page["rows"]),
            )
            if inserted.rowcount != len(page["rows"]):
                # Retried pages are safe only if the same immutable record was acknowledged.
                for row in page["rows"]:
                    known = db.execute(
                        "SELECT checksum FROM candidate WHERE experiment=? AND task=? AND attempt=?",
                        (uid, row["task"], row["attempt"]),
                    ).fetchone()
                    if not known or known["checksum"] != row["checksum"]:
                        raise ValueError("Conflicting candidate record. Rebuild the index.")
            db.executemany(
                """INSERT OR IGNORE INTO candidate_issue(id,reason)
                SELECT id,? FROM candidate WHERE experiment=? AND task=? AND attempt=?""",
                ((r["reason"], uid, r["task"], r["attempt"]) for r in page["rows"] if r.get("reason")),
            )
            incomplete = page["more"] or page.get("retry", False)
            first = next((row for row in page["rows"] if row.get("first") and row["status"] == "CONVERGED"), None)
            saved = db.execute("SELECT state FROM experiment WHERE id=?", (uid,)).fetchone()
            if saved and saved[0]:
                state = json.loads(saved[0])
                if "first_available" not in state:
                    available = self._first_available(db, uid, state, first)
                    if available:
                        state["first_available"] = available
                        db.execute("UPDATE experiment SET state=? WHERE id=?", (json.dumps(state), uid))
                if not incomplete:
                    attempted = sum(task.get("attempted", 0) for task in state["tasks"])
                    count = db.execute("SELECT COUNT(*) FROM candidate WHERE experiment=?", (uid,)).fetchone()[0]
                    incomplete = count < attempted
            db.execute(
                "UPDATE experiment SET cursor=?,incomplete=? WHERE id=?",
                (json.dumps(page["cursor"]), int(incomplete), uid),
            )

    def candidate(self, cid):
        with self.connection() as db:
            row = db.execute(
                "SELECT * FROM candidate LEFT JOIN candidate_issue USING(id) WHERE id=?", (cid,)
            ).fetchone()
            if not row:
                raise KeyError("Unknown candidate. Reload the experiment.")
            return dict(row)

    def _selected_rows(self, db, uid, options):
        """Read one immutable selection, using the same grouping and tie order as the UI."""
        if options.ids:
            for cid in dict.fromkeys(options.ids):
                row = db.execute("SELECT * FROM candidate WHERE id=? AND experiment=?", (cid, uid)).fetchone()
                if row is None:
                    raise ValueError("Missing candidate or candidate belongs to another experiment")
                yield row
        elif options.view == "ranked":
            yield from db.execute(
                """WITH ranked AS (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY task, composition ORDER BY enthalpy, candidate, attempt
                    ) AS position,
                    MIN(enthalpy) OVER (PARTITION BY task, composition) AS minimum
                    FROM candidate WHERE experiment=:uid AND status='CONVERGED'
                )
                SELECT * FROM ranked WHERE position<=:top_n
                  AND (:window IS NULL OR enthalpy<=minimum+:window/1000.0+1e-12)
                ORDER BY task, composition, position""",
                {"uid": uid, "top_n": options.top_n, "window": options.window},
            )
        else:
            yield from db.execute(
                """SELECT * FROM candidate WHERE experiment=? AND (?='all' OR status=?)
                ORDER BY task,composition,attempt""",
                (uid, options.view, options.view),
            )

    def export_rows(self, uid, options):
        """Freeze a consistent SQLite snapshot. Release the read lock before remote file checks."""
        with tempfile.SpooledTemporaryFile(max_size=4 * 1024 * 1024, mode="w+t", encoding="utf-8") as snapshot:
            with self.connection() as db:
                db.execute("BEGIN")
                entry = db.execute("SELECT incomplete FROM experiment WHERE id=?", (uid,)).fetchone()
                if not entry or entry["incomplete"]:
                    raise ValueError("Index incomplete. Refresh before exporting.")
                for row in self._selected_rows(db, uid, options):
                    snapshot.write(json.dumps(dict(row), allow_nan=False) + "\n")
            snapshot.seek(0)
            for line in snapshot:
                yield json.loads(line)

    def summary(self, uid):
        """Never average or rank enthalpies across task or composition boundaries."""
        with self.connection() as db:
            return [
                dict(row)
                for row in db.execute(
                    """SELECT task, composition, COUNT(*) AS attempted,
                   SUM(status='CONVERGED') AS converged, SUM(status='GENERATED') AS generated,
                   SUM(status='NONCONVERGED') AS nonconverged, SUM(status='GENERATION_FAILED') AS generation_failed,
                   SUM(status='INVALID') AS invalid,
                   MIN(CASE WHEN status='CONVERGED' THEN enthalpy END) AS minimum
                   FROM candidate WHERE experiment=? GROUP BY task,composition ORDER BY task,composition""",
                    (uid,),
                )
            ]

    def results(
        self, uid, task, composition, *, top_n=10, window=None, offset=0, limit=100, view="ranked", anchor=None
    ):
        """Rank per-atom enthalpy (eV) and apply a window in meV relative to the converged minimum."""
        if view not in {"ranked", "all", "GENERATED", "CONVERGED", "NONCONVERGED", "INVALID", "GENERATION_FAILED"}:
            raise ValueError("Unknown result view")
        params = {"uid": uid, "task": task, "formula": composition, "offset": offset, "limit": limit}
        params["state"] = "CONVERGED" if view == "ranked" else view
        params["ceiling"] = None
        with self.connection() as db:
            db.execute("BEGIN")
            total, minimum, maximum, last = db.execute(
                """SELECT COUNT(*), MIN(enthalpy), MAX(enthalpy), MAX(attempt)
                FROM candidate WHERE experiment=:uid AND task=:task AND composition=:formula
                AND status='CONVERGED'""",
                params,
            ).fetchone()
            if view == "ranked" and window is not None and minimum is not None:
                # 1e-12 eV/atom tolerates cancellation at the inclusive upper boundary.
                params["ceiling"] = minimum + window / 1000.0 + 1e-12
            count = db.execute(
                """SELECT COUNT(*) FROM candidate WHERE experiment=:uid AND task=:task AND composition=:formula
                AND (:state='all' OR status=:state) AND (:ceiling IS NULL OR enthalpy<=:ceiling)""",
                params,
            ).fetchone()[0]
            if view == "ranked" and top_n:
                count = min(count, top_n)
            if anchor:
                params["offset"] = _anchor_page(db, params, anchor, count, view == "ranked")
            if view == "ranked" and top_n:
                params["limit"] = max(0, min(limit, count - params["offset"]))
            if view == "ranked":
                page = db.execute(
                    """SELECT * FROM candidate WHERE experiment=:uid AND task=:task AND composition=:formula
                    AND status='CONVERGED' AND (:ceiling IS NULL OR enthalpy<=:ceiling)
                    ORDER BY enthalpy, candidate, attempt LIMIT :limit OFFSET :offset""",
                    params,
                )
            else:
                page = db.execute(
                    """SELECT * FROM candidate LEFT JOIN candidate_issue USING(id)
                    WHERE experiment=:uid AND task=:task AND composition=:formula
                    AND (:state='all' OR status=:state) ORDER BY attempt LIMIT :limit OFFSET :offset""",
                    params,
                )
            rows = [dict(row) for row in page]
            for row in rows:
                row["delta"] = (
                    (row["enthalpy"] - minimum) * 1000 if row["status"] == "CONVERGED" and minimum is not None else None
                )
            bins, trend = [], []
            if total:
                params.update(low=minimum, width=(maximum - minimum) / 24 or 1.0)
                bins = [
                    dict(row)
                    for row in db.execute(
                        """SELECT MIN(23,CAST((enthalpy-:low)/:width AS INTEGER)) AS bin,
                    MIN(enthalpy) AS low,MAX(enthalpy) AS high,COUNT(*) AS count
                    FROM candidate WHERE experiment=:uid AND task=:task AND composition=:formula AND status='CONVERGED' GROUP BY bin ORDER BY bin""",
                        params,
                    )
                ]
                params["step"] = max(1, last // 100)
                trend = [
                    list(row)
                    for row in db.execute(
                        """SELECT MAX(attempt),MIN(enthalpy) FROM candidate WHERE experiment=:uid AND task=:task AND composition=:formula AND status='CONVERGED'
                    GROUP BY (attempt-1)/:step ORDER BY MAX(attempt)""",
                        params,
                    )
                ]
        return {
            "rows": rows,
            "offset": params["offset"],
            "count": count,
            "converged": total,
            "minimum": minimum,
            "insufficient": bool(view == "ranked" and top_n and count < top_n),
            "bins": bins,
            "trend": trend,
        }
