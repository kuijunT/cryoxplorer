"""Validate resource file identities and serve incremental, bounded monitoring pages."""

import json
import re
import time
from datetime import datetime

from cryoxplorer.agent.accounting import accounting
from cryoxplorer.agent.resources import check_files
from cryoxplorer.paths import contains_symlink
from cryoxplorer.store import write_json

PAGE = 2000
INSTANCE_LIMIT = 256


def _folders(base, count):
    if contains_symlink(base):
        raise ValueError("Unsafe resource directory")
    if not base.is_dir():
        return
    for parent in sorted(base.iterdir()):
        if not re.fullmatch(r"0|[1-9][0-9]{0,8}", parent.name):
            continue
        if int(parent.name) >= count or parent.is_symlink() or not parent.is_dir():
            raise ValueError("Unsafe resource task directory")
        for path in sorted(parent.iterdir()):
            if path.is_symlink() or not path.is_dir() or not re.fullmatch("[a-f0-9]{32}", path.name):
                raise ValueError("Unsafe resource instance directory")
            yield int(parent.name), path


def _number(value):
    return type(value) in (int, float) and 0 <= value < 1e30


def _state(folder, entry, index, jobs):
    path = folder / "summary.json"
    check_files(path)
    if not path.is_file():
        return None
    if path.stat().st_size > 16384:
        raise ValueError("Invalid resource summary size")
    state = json.loads(path.read_text())
    if (
        state["experiment"] != entry["id"]
        or state["instance"] != folder.name
        or state["index"] != index
        or type(state.get("part", 0)) is not int
        or state.get("part", 0) < 0
        or state["task"] != entry["systems"][index]
        or (jobs is not None and jobs.get(state["job"]) != index)
        or (jobs is None and state["job"] is not None)
        or not all(_number(state[field]) for field in ("start", "through", "cpu_seconds", "sampled"))
        or type(state.get("cpu_incomplete", False)) is not bool
        or not all(type(state[field]) is int and state[field] >= 0 for field in ("seq", "sealed", "archive_bytes"))
        or state["through"] < state["start"]
        or state["through"] >= 253402300800
        or state["sealed"] > state["seq"]
        or state["end"] not in (None, state["through"])
    ):
        raise ValueError("Resource identity or interval mismatch")
    return state


def _point(line, previous, maximum):
    if len(line) > 8192 or not line.endswith(b"\n"):
        raise ValueError("Invalid resource sample")
    row = json.loads(line)
    if (
        type(row["seq"]) is not int
        or not previous < row["seq"] <= maximum
        or not _number(row["time"])
        or not _number(row["dt"])
        or row["dt"] > 65
        or any(row[key] is not None and not _number(row[key]) for key in ("cpu", "rss", "sm", "vram"))
        or (row["sm"] is not None and row["sm"] > 100 + 1e-8)
    ):
        raise ValueError("Invalid resource sample or sequence")
    return row


def _delta(folder, state, cursor, limit):
    """Reconcile sealed minute records before returning just the unseen 5-second tail."""
    offset, seq = cursor.get("archive", 0), cursor.get("seq", 0)
    if not all(type(value) is int and value >= 0 for value in (offset, seq)):
        raise ValueError("Invalid resource cursor")
    if offset > state["archive_bytes"] or seq > state["seq"]:
        raise ValueError("Resource files were truncated. Clear the local cache and reconnect.")
    archive, timeline = folder / "minutes.jsonl", folder / "timeline.jsonl"
    rows = []
    if offset < state["archive_bytes"]:
        check_files(archive)
        with archive.open("rb") as stream:
            stream.seek(offset)
            previous = 0
            while len(rows) < limit and stream.tell() < state["archive_bytes"]:
                point = _point(stream.readline(8193), previous, state["sealed"])
                rows.append(point)
                previous = point["seq"]
            offset = stream.tell()
            if offset > state["archive_bytes"]:
                raise ValueError("Inconsistent resource archive")
        seq = max(seq, previous)
    if offset == state["archive_bytes"] and seq < state["seq"] and len(rows) < limit:
        check_files(timeline)
        with timeline.open("rb") as stream:
            previous = 0
            while len(rows) < limit and previous < state["seq"]:
                point = _point(stream.readline(8193), previous, state["seq"])
                previous = point["seq"]
                if previous > seq:
                    if previous != seq + 1:
                        raise ValueError("Resource timeline changed during compaction. Refresh to retry.")
                    rows.append(point)
                    seq = previous
    return {"summary": state, "cursor": {"archive": offset, "seq": seq}, "points": rows}


def _resumes(control):
    """Use confirmed resume events only. Connection loss is not a pause."""
    path = control / "events.jsonl"
    check_files(path)
    stamps = []
    requested = {}
    if path.is_file():
        with path.open() as stream:
            for line in stream:
                if line.endswith("\n"):
                    event = json.loads(line)
                    if event["action"] == "resume":
                        stamp = datetime.fromisoformat(event["time"]).timestamp()
                        if event["result"] == "pending":
                            requested[event["request_id"]] = stamp
                        elif event["result"] == "accepted":
                            stamps.append(requested.get(event["request_id"], stamp))
    return stamps


def _rollup(base, entry, states, meta):
    """Persist a rebuildable experiment record, including the inputs to the client report."""
    path = base / "summary.json"
    check_files(path)
    span = 0
    end = 0
    for row in sorted(states, key=lambda item: item["start"]):
        span += max(0, row["through"] - max(end, row["start"]))
        end = max(end, row["through"])
    observed = sum(row["cpu_seconds"] for row in states) if states else None
    incomplete = any(row.get("cpu_incomplete") for row in states)
    summary = {
        "experiment": entry["id"],
        **({"budget": entry["resources"]} if "resources" in entry else {}),
        "config_hash": entry["config_hash"],
        "elapsed": span if states else None,
        "task_seconds": sum(row["through"] - row["start"] for row in states) if states else None,
        "cpu_seconds": None if incomplete else observed,
        **({"cpu_seconds_lower_bound": observed} if incomplete else {}),
        "instances": states,
        **meta,
    }
    if not path.exists() or json.loads(path.read_text()) != summary:
        write_json(path, summary)


def read_usage(control, root, entry, data, cache):
    """Read an experiment, never a caller-selected file, process or scheduler job."""
    if entry["imported"]:
        return {"items": [], "jobs": [], "resumes": [], "warnings": ["history"], "more": False}
    cursor = data.get("cursor", {})
    if not isinstance(cursor, dict):
        raise ValueError("Expected a resource cursor")
    jobs = None
    meta = {"jobs": [], "resumes": _resumes(control), "warnings": []}
    if entry["settings"].get("slurm") is not None:
        jobs, meta["jobs"], warning = accounting(root, entry["id"], cache)
        if warning:
            meta["warnings"].append(warning)
    base = control / "resources"
    states = []
    items = []
    remaining = PAGE
    more = False
    for index, folder in _folders(base, len(entry["systems"])):
        state = _state(folder, entry, index, jobs)
        if not state:
            continue
        states.append(state)
        position = cursor.get(folder.name, {})
        if not isinstance(position, dict):
            raise ValueError("Invalid resource cursor")
        if (
            position.get("seq") == state["seq"]
            and position.get("archive") == state["archive_bytes"]
            and position.get("status") == state["status"]
        ):
            continue
        if remaining <= 0 or len(items) >= INSTANCE_LIMIT:
            more = True
            continue
        delta = _delta(folder, state, position, remaining)
        delta["cursor"]["status"] = state["status"]
        items.append(delta)
        remaining -= len(delta["points"])
        if delta["cursor"]["seq"] < state["seq"] or delta["cursor"]["archive"] < state["archive_bytes"]:
            more = True
    if states or meta["jobs"]:
        try:
            _rollup(base, entry, states, meta)
        except (OSError, ValueError):
            meta["warnings"].append("summary_unavailable")
    return {**meta, "items": items, "more": more, "timestamp": time.time()}
