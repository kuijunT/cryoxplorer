"""Command-line interface for benchmark dataset preparation and export."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from cryoxplorer.datasets.benchmark import (
    build_benchmark,
    build_balanced_levels,
    fetch_from_mp,
    read_from_csv,
)
from cryoxplorer.datasets.mp import DEFAULT_MP_TIMEOUT


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a crystal benchmark from Materials Project or a local CSV.")
    parser.add_argument("--source", choices=("mp", "csv"), required=True, help="Structure data source.")
    parser.add_argument("--input", type=Path, help="Input CSV for --source csv.")
    parser.add_argument("--dataset", default="crystal_bench_v1", help="Stable dataset name.")
    parser.add_argument(
        "--output-dir", type=Path, default=Path("data/benchmark"), help="Root directory for benchmark datasets."
    )
    parser.add_argument(
        "--levels",
        nargs="+",
        default=None,
        help="Difficulty levels to sample; omit this to create balanced L1/L3/L5/L8 files.",
    )
    parser.add_argument("--per-level", type=int, default=200, help="Number of structures sampled from each level.")
    parser.add_argument("--seed", type=int, default=20260727, help="Random sampling seed.")
    parser.add_argument("--batch-size", type=int, default=250, help="Materials Project request batch size.")
    parser.add_argument("--symprec", type=float, default=0.01, help="Pymatgen symmetry tolerance.")
    parser.add_argument("--angle-tolerance", type=float, default=5.0, help="Pymatgen angle tolerance in degrees.")
    parser.add_argument("--limit", type=int, help="Only read the first N source structures.")
    parser.add_argument(
        "--timeout", type=int, default=DEFAULT_MP_TIMEOUT, help="Materials Project request timeout in seconds."
    )
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing manifest and changed CIF files.")
    parser.add_argument("--dry-run", action="store_true", help="Analyze and sample without writing output files.")
    return parser.parse_args(argv)


def validate_args(args: argparse.Namespace) -> None:
    if args.source == "csv" and args.input is None:
        raise ValueError("--source csv 必须同时指定 --input。")
    if args.source == "mp" and args.input is not None:
        raise ValueError("--input 仅适用于 --source csv。")
    if args.input is not None and not args.input.is_file():
        raise FileNotFoundError(f"找不到输入 CSV：{args.input}")
    if args.per_level < 1:
        raise ValueError("--per-level 必须大于 0。")
    if args.batch_size < 1:
        raise ValueError("--batch-size 必须大于 0。")
    if args.limit is not None and args.limit < 1:
        raise ValueError("--limit 必须大于 0。")
    if args.timeout < 1:
        raise ValueError("--timeout 必须大于 0。")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        validate_args(args)
        if args.source == "mp":
            api_key = os.environ.get("MP_API_KEY")
            if not api_key:
                raise RuntimeError("未设置 MP_API_KEY 环境变量。")
            dataframe = fetch_from_mp(
                api_key=api_key, batch_size=args.batch_size, limit=args.limit, timeout=args.timeout
            )
        else:
            dataframe = read_from_csv(
                args.input, limit=args.limit, api_key=os.environ.get("MP_API_KEY"), timeout=args.timeout
            )
        if args.levels is None:
            build_balanced_levels(
                dataframe=dataframe,
                dataset=args.dataset,
                output_dir=args.output_dir,
                symprec=args.symprec,
                angle_tolerance=args.angle_tolerance,
                overwrite=args.overwrite,
                dry_run=args.dry_run,
            )
        else:
            build_benchmark(
                dataframe=dataframe,
                dataset=args.dataset,
                output_dir=args.output_dir,
                selected_levels=args.levels,
                n_per_level=args.per_level,
                random_seed=args.seed,
                symprec=args.symprec,
                angle_tolerance=args.angle_tolerance,
                overwrite=args.overwrite,
                dry_run=args.dry_run,
            )
    except (OSError, RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
