"""Transactional resource cursors and sampling history, independent of candidate indexing."""

import json
import math
import re
import time
from collections import defaultdict

from matcsg_client.usage import METRICS, sample_totals, segments

ALL_TASKS = -1


def cursor(index, uid):
    """Return per-launch offsets, including launches from prior resume operations."""
    with index.connection() as db:
        return {
            row["instance"]: json.loads(row["cursor"])
            for row in db.execute("SELECT instance, cursor FROM resource_instance WHERE experiment=?", (uid,))
        }


def _number(value):
    return type(value) in (int, float) and 0 <= value < 1e30


def _validate_slots(point):
    """Reject overlapping or invalid subsamples before they reach the interval sweep."""
    if "slots" not in point:
        return
    slots = point["slots"]
    if not isinstance(slots, list) or not 1 <= len(slots) <= 128:
        raise ValueError("Invalid resource sample slots")
    previous = 0
    duration = 0
    for slot in slots:
        if not isinstance(slot, list) or len(slot) != 5:
            raise ValueError("Invalid resource sample slot")
        offset, dt, rss, sm, vram = slot
        if (
            not _number(offset)
            or not _number(dt)
            or offset < previous - 1e-5
            or offset + dt > 70
            or any(value is not None and not _number(value) for value in (rss, sm, vram))
            or (sm is not None and sm > 100)
        ):
            raise ValueError("Invalid resource sample slot values")
        previous = offset + dt
        duration += dt
    if not math.isclose(duration, point["dt"], abs_tol=1e-4):
        raise ValueError("Invalid resource sample coverage")


def _validate(item, entry):
    state = item["summary"]
    task = state["index"]
    if (
        state["experiment"] != entry["id"]
        or type(task) is not int
        or not 0 <= task < len(entry["systems"])
        or state["task"] != entry["systems"][task]
        or not re.fullmatch(r"[a-f0-9]{32}", state["instance"])
        or not all(_number(state[key]) for key in ("start", "through", "cpu_seconds", "sampled"))
        or type(state.get("cpu_incomplete", False)) is not bool
        or state["through"] < state["start"]
        or state["through"] >= 253402300800
        or state["end"] not in (None, state["through"])
        or not all(type(state[key]) is int and state[key] >= 0 for key in ("seq", "sealed", "archive_bytes"))
        or state["sealed"] > state["seq"]
        or type(state["uses_gpu"]) is not bool
        or not isinstance(state["node"], str)
    ):
        raise ValueError("Unexpected resource identity or measurement")
    previous = 0
    for point in item["points"]:
        if (
            type(point["seq"]) is not int
            or not previous < point["seq"] <= state["seq"]
            or not _number(point["time"])
            or point["time"] > state["through"]
            or not _number(point["dt"])
            or point["dt"] > 65
            or any(point[key] is not None and not _number(point[key]) for key in METRICS)
            or (point["sm"] is not None and point["sm"] > 100 + 1e-8)
        ):
            raise ValueError("Invalid resource sample")
        _cpu_duration(point)
        _validate_slots(point)
        previous = point["seq"]


def _cpu_duration(point):
    """Return the sampled wall time in seconds for a CPU rate, excluding gaps."""
    weights = point.get("weights", {})
    if not isinstance(weights, dict):
        raise ValueError("Invalid resource sample weights")
    duration = weights.get("cpu", point["dt"])
    if not _number(duration) or duration > point["dt"] + 1e-5:
        raise ValueError("Invalid CPU sample duration")
    return duration if point["cpu"] is not None else 0


def _check_final_cpu(db, key, state, points, limit):
    """Recover an observed lower bound for older samplers with a missing final rate."""
    if state["end"] is None or state.get("cpu_incomplete") or not points or points[-1]["seq"] != state["seq"]:
        return
    last = points[-1]
    if _cpu_duration(last) >= last["dt"]:
        return
    # Read the complete, deduplicated series only for a suspect final interval.
    # The normal all-systems view keeps just the last point per instance.
    samples = points
    if limit == 1 and state["seq"] > 1:
        rows = db.execute("SELECT point FROM resource_sample WHERE experiment=? AND task=? AND instance=?", key)
        samples = (json.loads(row[0]) for row in rows)
    observed = math.fsum(p["cpu"] * _cpu_duration(p) for p in samples if p["cpu"] is not None)
    # Legacy records omit the clock frequency. Ignore sub-tenth-second rounding.
    if observed > state["cpu_seconds"] + 0.1:
        state.update(cpu_incomplete=True, final_cpu_seconds=state["cpu_seconds"], cpu_seconds=observed)


def _bounds(point):
    """Use half-open UTC minutes. A sample can span a boundary or include a gap."""
    end = point["dt"]
    if "slots" in point:
        offset, duration = point["slots"][-1][:2]
        end = offset + duration
    first = int(point["time"] // 60)
    last = math.ceil((point["time"] + end) / 60) - 1
    return first, max(first, last)


def insert(index, entry, page):
    """Switch from raw points to compacted minutes and advance offsets in one transaction."""
    uid = entry["id"]
    metadata = {k: page[k] for k in ("jobs", "resumes", "warnings", "more")}
    metadata["synced"] = time.time()
    metadata["timestamp"] = page.get("timestamp", metadata["synced"])
    changed = set()
    with index.connection() as db:
        db.execute(
            """INSERT INTO resource_sync VALUES (?,?)
            ON CONFLICT(experiment) DO UPDATE SET metadata=excluded.metadata""",
            (uid, json.dumps(metadata, allow_nan=False)),
        )
        for item in page["items"]:
            _validate(item, entry)
            state = item["summary"]
            key = (uid, state["index"], state["instance"])
            db.execute(
                """INSERT INTO resource_instance VALUES (?,?,?,?,?)
                ON CONFLICT(experiment, task, instance)
                DO UPDATE SET summary=excluded.summary, cursor=excluded.cursor""",
                (*key, json.dumps(state, allow_nan=False), json.dumps(item["cursor"])),
            )
            # Drop replaced samples as each archived page arrives. During a
            # long catch-up the raw tail must never overlap a committed minute.
            replaced = max((p["seq"] for p in item["points"] if p["seq"] <= state["sealed"]), default=0)
            if replaced:
                db.execute(
                    """DELETE FROM resource_sample
                    WHERE experiment=? AND task=? AND instance=? AND seq<=? AND minute=0""",
                    (*key, replaced),
                )
            rows = []
            for point in item["points"]:
                first, last = _bounds(point)
                changed.update(range(first, last + 1))
                sealed = int(point["seq"] <= state["sealed"])
                rows.append((*key, point["seq"], json.dumps(point, allow_nan=False), sealed, first, last))
            db.executemany("INSERT OR REPLACE INTO resource_sample VALUES (?,?,?,?,?,?,?,?)", rows)
        # NULL marks an invalidated aggregate. Repeated arrivals for the same
        # minute require only one merge, even when several workers reconnect.
        db.executemany(
            "INSERT OR REPLACE INTO resource_minute(experiment,task,bucket) VALUES (?,-1,?)",
            [(uid, bucket) for bucket in changed],
        )


def _within(items, bucket):
    start = bucket * 60
    for left, right, values in segments(items):
        left, right = max(left, start), min(right, start + 60)
        if left < right:
            yield left, right, values


def _merge_minute(db, uid, bucket):
    """Aggregate only measurements that overlap this minute, including late arrivals."""
    by_instance = {}
    tasks = defaultdict(list)
    # An input covers at most 70 seconds, so only two previous buckets can overlap.
    rows = db.execute(
        """SELECT s.task,s.instance,s.point,i.summary FROM resource_sample s
        JOIN resource_instance i USING(experiment,task,instance)
        WHERE s.experiment=? AND s.first_bucket BETWEEN ? AND ? AND s.last_bucket>=?
        ORDER BY s.task,s.instance,s.seq""",
        (uid, bucket - 2, bucket, bucket),
    )
    for task, instance, point, state in rows:
        if instance not in by_instance:
            item = {"summary": json.loads(state), "points": []}
            by_instance[instance] = item
            tasks[task].append(item)
        by_instance[instance]["points"].append(json.loads(point))
    combined = list(_within(list(by_instance.values()), bucket))
    summaries: list[tuple] = [(uid, ALL_TASKS, bucket, *sample_totals(combined), json.dumps(combined, allow_nan=False))]
    for task, items in tasks.items():
        stats = sample_totals(_within(items, bucket))
        summaries.append((uid, task, bucket, *stats, None))
    db.execute("DELETE FROM resource_minute WHERE experiment=? AND bucket=?", (uid, bucket))
    db.executemany("INSERT INTO resource_minute VALUES (?,?,?,?,?,?,?,?,?)", summaries)


def _prepare(db, uid):
    """Rebuild in short transactions, then retain a consistent snapshot for the reader."""
    pending = "SELECT bucket FROM resource_minute WHERE experiment=? AND task=-1 AND series IS NULL LIMIT 30"
    while True:
        db.execute("BEGIN")
        if not db.execute(pending, (uid,)).fetchone():
            return
        db.rollback()
        db.execute("BEGIN IMMEDIATE")
        for row in db.execute(pending, (uid,)).fetchall():
            _merge_minute(db, uid, row[0])
        db.commit()


def read(index, uid, *, scope=None, window=0, syncing=False):
    """Read one chart plus all task totals. Omit scope to inspect the original samples."""
    with index.connection() as db:
        if scope is None or syncing:
            db.execute("BEGIN")
        else:
            _prepare(db, uid)
        row = db.execute("SELECT metadata FROM resource_sync WHERE experiment=?", (uid,)).fetchone()
        if not row:
            return None
        page = json.loads(row["metadata"])
        items = []
        for row in db.execute("SELECT task, instance, summary FROM resource_instance WHERE experiment=?", (uid,)):
            # Only the selected system needs its full timeline. Live readings
            # and the details table use the last observation of each worker.
            limit = -1 if not syncing and (scope is None or scope == row["task"]) else 1
            key = (uid, row["task"], row["instance"])
            values = db.execute(
                """SELECT point FROM resource_sample WHERE experiment=? AND task=? AND instance=?
                ORDER BY seq DESC LIMIT ?""",
                (*key, limit),
            )
            points = [json.loads(r[0]) for r in values]
            points.reverse()
            state = json.loads(row["summary"])
            if not syncing:
                _check_final_cpu(db, key, state, points, limit)
            items.append({"summary": state, "points": points})
        if syncing:
            # Wait for all systems before merging the same historical minutes
            # repeatedly. A disconnected reader can still rebuild a partial view.
            return {**page, "items": items, "more": True, "totals": {}, "combined": []}
        if scope is not None:
            totals = db.execute(
                """SELECT task,SUM(sampled),SUM(gpu_seconds),SUM(sm_integral),MAX(peak_rss),MAX(peak_vram)
                FROM resource_minute WHERE experiment=? GROUP BY task""",
                (uid,),
            )
            page["totals"] = {row[0]: row[1:] for row in totals}
            page["combined"] = []
            if scope == ALL_TASKS:
                end = max((item["summary"]["through"] for item in items), default=0)
                first = int((end - window) // 60) if window else 0
                for row in db.execute(
                    "SELECT series FROM resource_minute WHERE experiment=? AND task=-1 AND bucket>=? ORDER BY bucket",
                    (uid, first),
                ):
                    page["combined"].extend(json.loads(row[0]))
        return {**page, "items": items}
