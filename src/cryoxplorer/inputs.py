"""Freeze formula input once, with one canonical composition normalization."""

import csv
from pathlib import Path

from cryoxplorer.records import component, digest


def read_inputs(formulas=None, csv_paths=None, *, preserve_raw=False):
    from cryoxplorer.datasets.schema import normalize_formula

    if bool(formulas) == bool(csv_paths):
        raise ValueError("Specify formula or CSV inputs, exclusively")
    rows, sources = [], []
    for filename in csv_paths or []:
        path = Path(filename).expanduser().resolve()
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames or "formula" not in reader.fieldnames:
                raise ValueError(f"Missing formula column: {path}")
            rows.extend(dict(row) for row in reader)
        sources.append({"path": str(path), "sha256": digest(path)})
    rows.extend({"formula": value} for value in formulas or [])
    for row in rows:
        if preserve_raw:
            row["original_formula"] = row.get("formula", "")
        row["formula"] = component(normalize_formula(row.get("formula", "")))
    if not rows:
        raise ValueError("No formula tasks")
    return sorted({row["formula"] for row in rows}), rows, sources
