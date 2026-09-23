"""Command-line interface for selecting low-enthalpy relaxation results."""

from __future__ import annotations

import argparse
import csv
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import TextIO

from airss_benchmark.evaluation.selection import (
    DEFAULT_BACKEND, DEFAULT_STRUCTURES_ROOT, RankedStructure, copy_selected_structures,
    select_lowest_energy_structures,
)


FIELDS = ("rank", "candidate_id", "result_path", "enthalpy_ev", "atom_count", "enthalpy_per_atom_ev")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Select the lowest-enthalpy converged structures from a completed AIRSS relaxation run. "
            "Candidates are ranked by enthalpy per atom."
        ),
        epilog=(
            "The run directory is resolved as STRUCTURES_ROOT/FORMULA/relax/BACKEND/RUN_ID. "
            "Without --run-id, the most recently updated run whose summary.json status is COMPLETE is used. "
            "Non-converged, archived, and unparseable results are excluded."
        ),
    )
    parser.add_argument("--formula", required=True, help="Chemical formula and formula-directory name.")
    parser.add_argument(
        "--top-n", type=int, default=1, help="Number of lowest-enthalpy structures to select (default: 1)."
    )
    parser.add_argument(
        "--structures-root", type=Path, default=DEFAULT_STRUCTURES_ROOT,
        help=f"AIRSS structure output root (default: {DEFAULT_STRUCTURES_ROOT})."
    )
    parser.add_argument("--backend", default=DEFAULT_BACKEND, help=f"Relaxation backend (default: {DEFAULT_BACKEND}).")
    parser.add_argument("--run-id", help="Exact relaxation run ID; defaults to the newest complete run.")
    parser.add_argument("--output", type=Path, help="CSV output path; defaults to standard output.")
    parser.add_argument("--cp", type=Path, help="Copy selected RES files into this directory.")
    return parser.parse_args(argv)


def write_selection_csv(selected: Iterable[RankedStructure], handle: TextIO) -> None:
    writer = csv.DictWriter(handle, fieldnames=FIELDS)
    writer.writeheader()
    for rank, item in enumerate(selected, start=1):
        writer.writerow({
            "rank": rank, "candidate_id": item.candidate_id, "result_path": str(item.result_path),
            "enthalpy_ev": item.enthalpy_ev, "atom_count": item.atom_count,
            "enthalpy_per_atom_ev": item.enthalpy_per_atom_ev,
        })


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        selected = select_lowest_energy_structures(
            formula=args.formula, n=args.top_n, structures_root=args.structures_root,
            backend=args.backend, run_id=args.run_id
        )
        copied = copy_selected_structures(selected, args.cp) if args.cp is not None else []
        if args.output is None:
            write_selection_csv(selected, sys.stdout)
        else:
            output_path = args.output.expanduser().resolve()
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with output_path.open("w", encoding="utf-8", newline="") as handle:
                write_selection_csv(selected, handle)
            print(f"已写入 {len(selected)} 个低焓结构到 {output_path}。")
        if copied:
            stream = sys.stderr if args.output is None else sys.stdout
            print(f"已复制 {len(copied)} 个结构到 {args.cp.expanduser().resolve()}。", file=stream)
        return 0
    except (OSError, RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
