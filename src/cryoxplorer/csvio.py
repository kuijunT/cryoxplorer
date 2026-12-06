"""Small CSV read/write helpers shared by dataset builders and evaluation reports."""

from __future__ import annotations

import csv
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Literal, TextIO

ExtraAction = Literal["raise", "ignore"]


def read_dict_rows(path: str | Path) -> tuple[list[str], list[dict[str, str]]]:
    """Read a UTF-8 CSV (BOM tolerated), preserving column order and unknown fields."""
    path = Path(path).expanduser().resolve()
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = list(reader.fieldnames or [])
        rows = [{field: (value or "") for field, value in row.items() if field is not None} for row in reader]
    return fields, rows


def write_dict_rows_to(
    handle: TextIO, fields: Iterable[str], rows: Iterable[Mapping[str, Any]], *, extrasaction: ExtraAction = "raise"
) -> None:
    """Write a header and rows to an open text stream with standard DictWriter semantics."""
    writer = csv.DictWriter(handle, fieldnames=list(fields), extrasaction=extrasaction)
    writer.writeheader()
    writer.writerows(rows)


def write_dict_rows(
    path: str | Path, fields: Iterable[str], rows: Iterable[Mapping[str, Any]], *, extrasaction: ExtraAction = "raise"
) -> Path:
    """Atomically write CSV rows and return the resolved path."""
    path = Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        write_dict_rows_to(handle, fields, rows, extrasaction=extrasaction)
    os.replace(temporary, path)
    return path
