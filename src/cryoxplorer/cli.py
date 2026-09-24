"""Top-level command dispatcher for CryoXplorer."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from importlib.metadata import PackageNotFoundError, version

from cryoxplorer.datasets.cli import main as benchmark_main
from cryoxplorer.evaluation.matching_cli import main as match_main
from cryoxplorer.evaluation.selection_cli import main as select_main
from cryoxplorer.generation.cli import main as generate_main
from cryoxplorer.relaxation.cli import main as relax_main
from cryoxplorer.slurm.cli import main as slurm_main


CommandMain = Callable[[list[str] | None], int]
COMMANDS: dict[str, tuple[str, CommandMain]] = {
    "benchmark": ("Build a benchmark dataset.", benchmark_main),
    "generate": ("Generate candidate structures.", generate_main),
    "relax": ("Relax generated structures.", relax_main),
    "select": ("Select low-energy structures.", select_main),
    "match": ("Match candidates against reference structures.", match_main),
    "slurm": ("Plan and manage Slurm jobs.", slurm_main),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cryox", description="CryoXplorer crystal structure exploration toolkit.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {_version()}")
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")
    for name, (help_text, _) in COMMANDS.items():
        subparsers.add_parser(name, add_help=False, help=help_text)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args, remaining = parser.parse_known_args(argv)
    if args.command is None:
        if remaining:
            parser.error(f"unrecognized arguments: {' '.join(remaining)}")
        parser.print_help()
        return 0
    original_prog = sys.argv[0]
    try:
        sys.argv[0] = f"cryox {args.command}"
        return COMMANDS[args.command][1](remaining)
    finally:
        sys.argv[0] = original_prog


def _version() -> str:
    try:
        return version("cryoxplorer")
    except PackageNotFoundError:
        return "0.1.0"


if __name__ == "__main__":
    raise SystemExit(main())
