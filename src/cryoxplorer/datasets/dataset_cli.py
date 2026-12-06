"""CLI for building standard datasets and enriching CSV references."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from cryoxplorer.datasets.builder import build_dataset
from cryoxplorer.datasets.mp import DEFAULT_MP_TIMEOUT
from cryoxplorer.datasets.reference import get_mp_references_structure


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a validated CryoXplorer input dataset.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    build_parser = subparsers.add_parser("build", help="Build dataset.csv and its reference CIF directory.")
    build_parser.add_argument("input_csv", type=Path)
    build_parser.add_argument("--output-dir", type=Path, required=True)
    build_parser.add_argument("--reference-dir", type=Path)
    build_parser.add_argument("--from-mp", action="store_true", help="Use Materials Project for unresolved references.")
    build_parser.add_argument("--timeout", type=int, default=DEFAULT_MP_TIMEOUT)
    build_parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.timeout < 1:
            raise ValueError("--timeout 必须大于 0。")
        api_key = os.environ.get("MP_API_KEY") if args.from_mp else None
        output = build_dataset(
            args.input_csv,
            args.output_dir,
            reference_dir=args.reference_dir,
            from_mp=args.from_mp,
            api_key=api_key,
            timeout=args.timeout,
            overwrite=args.overwrite,
        )
    except (OSError, RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"标准 dataset 已写入：{output}")
    return 0


def getref_main(argv: list[str] | None = None) -> int:
    """Compatibility-friendly thin CLI for direct reference enrichment."""
    parser = argparse.ArgumentParser(description="Resolve missing Materials Project reference structures in a CSV.")
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--output-csv", type=Path)
    parser.add_argument("--missing-csv", type=Path)
    parser.add_argument("--timeout", type=int, default=DEFAULT_MP_TIMEOUT)
    args = parser.parse_args(argv)
    try:
        if args.timeout < 1:
            raise ValueError("--timeout 必须大于 0。")
        output = get_mp_references_structure(
            args.csv,
            args.output_dir,
            output_csv=args.output_csv,
            missing_csv=args.missing_csv,
            api_key=os.environ.get("MP_API_KEY"),
            timeout=args.timeout,
        )
    except (OSError, RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"已写入带 reference_cif 的 CSV：{output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
