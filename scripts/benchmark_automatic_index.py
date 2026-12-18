"""Stress parallel attempt IDs, out-of-order delivery, crash recovery and SQLite ranking.

Run with both the Client and Core available. Synthetic records replace the disk
enumerator, artifact validation and the SSH link. All pagination, sparse
acknowledgements, indexing and ranking use the production implementations.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from cryox_client.cache import Index

from cryoxplorer.agent import artifacts
from cryoxplorer.optimization.planning import split_attempts
from cryoxplorer.store import commit_path


def simulate(root: Path, count: int = 100_000, parts: int = 32) -> dict:
    """Replay two waves, with one missing record per shard and one lost page acknowledgement."""
    bounds = split_attempts(count, parts)
    if count < parts * 4:
        raise ValueError("Use at least four candidates per shard")
    run = {"spec": {"formulas": ["Si"], "optimization": {"systems": [dict(formula="Si", count=count)]}}}
    directory = root / "Si" / "records"
    directory.mkdir(parents=True)
    database = root / "cache.sqlite3"
    index = Index(database)
    uid = "synthetic"
    index.register("isolated", {"id": uid})
    index.status(uid, {"tasks": [{"attempted": count}]})
    commits = set()
    expected = []
    received = set()
    page_count = cursor_bytes = 0
    gaps = {b - 1 for _, b in bounds}
    # Model a late queue slot. Most candidates to the right of this gap finish first.
    if parts > 1:
        gaps.update(range(1, bounds[0][1] + 1))
    committed = "2026-12-18T00:00:00+00:00"
    (root / ".first.json").write_text(json.dumps(dict(task="Si", attempt=count, committed=committed)))
    # The first-page fast path checks visibility before asking for the
    # synthetic payload. Its marker lives in this disposable directory only.
    commit_path(root / "Si", count).touch(exist_ok=False)

    def enumerate_ids(folder, last, later):
        if not later.issubset(commits) or any(n not in commits for n in range(1, last + 1)):
            raise ValueError("Lost an acknowledged candidate")
        return sorted(n for n in commits if n > last)

    def synthetic_row(folder, manifest, number):
        if number not in commits or number in received:
            raise ValueError("Missing or duplicated record")
        received.add(number)
        return {
            "attempt": number,
            "status": "CONVERGED" if number % 7 or number == count else "NONCONVERGED",
            "candidate_id": f"Si-{number:08d}",
            "composition": {"Si": 1},
            "atom_count": 1,
            "energy_ev": -number / 10000,
            "input_path": "i.cell",
            "result_path": "r.res",
            "committed_at": committed,
        }, f"{number:064x}"

    start = time.monotonic()
    with patch.object(artifacts, "_attempts", enumerate_ids), patch.object(artifacts, "verified", synthetic_row):
        for wave in (False, True):
            for a, b in reversed(bounds):
                for n in range(a, b + 1):
                    if (n in gaps) == wave:
                        if n in commits:
                            raise ValueError("Overlapping shards")
                        commits.add(n)
                        if n % 7 or n == count:
                            expected.append(n)
            stamp = directory.stat().st_mtime_ns + 1_000_000
            os.utime(directory, ns=(stamp, stamp))
            while True:
                page = artifacts.records(root, run, index.cursor(uid))
                if not page_count and not page["rows"][0].get("first"):
                    raise ValueError("First valid structure did not receive priority")
                cursor_bytes = max(cursor_bytes, len(json.dumps(page["cursor"])))
                index.insert(uid, page)
                page_count += 1
                if page_count == 1:
                    index = Index(database)
                    index.insert(uid, page)  # duplicate delivery after reconnect must be idempotent
                if not page["more"]:
                    break
    elapsed = time.monotonic() - start
    if received != set(range(1, count + 1)) or index.cursor(uid)["Si"]["attempt"] != count:
        raise ValueError("Incomplete candidate index after recovery")
    query = time.monotonic()
    results = index.results(uid, "Si", "Si", top_n=10)
    query = time.monotonic() - query
    if (
        results["converged"] != len(expected)
        or [r["attempt"] for r in results["rows"]] != sorted(expected, reverse=True)[:10]
    ):
        raise ValueError("Ranking changed after out-of-order merge")
    if index.results(uid, "Si", "Si", view="all")["count"] != count:
        raise ValueError("Duplicate or missing SQLite rows")
    return dict(
        count=count,
        parts=parts,
        pages=page_count,
        late=len(gaps),
        converged=len(expected),
        top10=[r["attempt"] for r in results["rows"]],
        max_cursor_bytes=cursor_bytes,
        index_seconds=elapsed,
        top10_seconds=query,
        bytes=database.stat().st_size,
    )


def main():
    """Use a temporary database so the test never contacts an actual experiment."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=100_000)
    parser.add_argument("--parts", type=int, default=32)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        print(json.dumps(simulate(Path(scratch), args.count, args.parts), indent=2))


if __name__ == "__main__":
    main()
