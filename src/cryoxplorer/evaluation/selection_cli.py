"""Command-line interface for selecting low-enthalpy relaxation results."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import TextIO

from cryoxplorer.csvio import write_dict_rows_to
from cryoxplorer.evaluation.selection import (
    RankedStructure,
    copy_selected_structures,
    select_lowest_energy_structures,
    select_task_structures,
)

FIELDS = ("rank", "candidate_id", "result_path", "enthalpy_ev", "atom_count", "enthalpy_per_atom_ev")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rank verified converged results from an explicit workflow run.")
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--formula")
    inputs.add_argument("--task-id")
    parser.add_argument("--composition", help="Reduced composition filter for task selection")
    parser.add_argument("--top-n", type=int, default=1)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, help="CSV output path; defaults to standard output.")
    parser.add_argument("--cp", type=Path, help="Copy selected RES files into this directory.")
    return parser.parse_args(argv)


def write_selection_csv(selected: Iterable[RankedStructure], handle: TextIO) -> None:
    selected = list(selected)
    task_rows = any(item.task_id is not None for item in selected)
    write_dict_rows_to(
        handle,
        (*FIELDS, "task_id", "composition") if task_rows else FIELDS,
        (
            {
                "rank": rank,
                "candidate_id": item.candidate_id,
                "result_path": str(item.result_path),
                "enthalpy_ev": item.enthalpy_ev,
                "atom_count": item.atom_count,
                "enthalpy_per_atom_ev": item.enthalpy_per_atom_ev,
                **({"task_id": item.task_id, "composition": item.composition} if task_rows else {}),
            }
            for rank, item in enumerate(selected, start=1)
        ),
    )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.task_id is not None:
            selected = select_task_structures(args.task_id, args.top_n, args.run, composition=args.composition)
        else:
            if args.composition is not None:
                raise ValueError("--composition requires --task-id")
            selected = select_lowest_energy_structures(formula=args.formula, n=args.top_n, run=args.run)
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
