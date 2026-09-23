"""Command-line interface for structure matching reports."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from airss_benchmark.evaluation.matching import (
    StructureMatchConfig, match_benchmark_csv, save_matched_structures, write_match_csv, write_match_split_csv,
)
from airss_benchmark.evaluation.selection import DEFAULT_BACKEND, DEFAULT_STRUCTURES_ROOT


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Match relaxed AIRSS structures to benchmark reference structures.")
    parser.add_argument("--csv", type=Path, required=True, help="Benchmark CSV containing formula and reference_cif.")
    parser.add_argument(
        "--structures-root", type=Path, default=DEFAULT_STRUCTURES_ROOT,
        help=f"AIRSS structure output root (default: {DEFAULT_STRUCTURES_ROOT})."
    )
    parser.add_argument("--output", type=Path, required=True, help="Path for the matching-result CSV.")
    parser.add_argument(
        "--success-output", type=Path, help="Success-group CSV (default: OUTPUT directory/success.csv)."
    )
    parser.add_argument("--fail-output", type=Path, help="Fail-group CSV (default: OUTPUT directory/fail.csv).")
    parser.add_argument(
        "--save-structures", action=argparse.BooleanOptionalAction, default=True,
        help="Save successfully matched candidate structures (default: enabled).",
    )
    parser.add_argument(
        "--structures-output-dir", type=Path,
        help="Directory for saved matched structures (default: OUTPUT_stem_structures).",
    )
    parser.add_argument("--top-n", type=int, default=1, help="Lowest-enthalpy candidates matched per formula.")
    parser.add_argument("--backend", default=DEFAULT_BACKEND, help=f"Relaxation backend (default: {DEFAULT_BACKEND}).")
    parser.add_argument("--run-id", help="Exact relaxation run ID; defaults to the newest complete run.")
    parser.add_argument("--ltol", type=float, default=0.2, help="Relative lattice tolerance (default: 0.2).")
    parser.add_argument("--stol", type=float, default=0.3, help="Site tolerance (default: 0.3).")
    parser.add_argument(
        "--angle-tolerance", type=float, default=5.0, help="Angular tolerance in degrees (default: 5.0)."
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        config = StructureMatchConfig(
            ltol=args.ltol, stol=args.stol, angle_tolerance=args.angle_tolerance
        )
        results = match_benchmark_csv(
            csv_path=args.csv, structures_root=args.structures_root, n=args.top_n,
            backend=args.backend, run_id=args.run_id, config=config
        )
        output_path = args.output.expanduser().resolve()
        if args.save_structures:
            structures_output_dir = args.structures_output_dir or output_path.with_name(
                f"{output_path.stem}_structures"
            )
            results = save_matched_structures(results, structures_output_dir)
        output_path = write_match_csv(results, output_path)
        success_path = args.success_output or output_path.with_name("success.csv")
        fail_path = args.fail_output or output_path.with_name("fail.csv")
        success_path, fail_path = write_match_split_csv(results, success_path, fail_path)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    matched = sum(item.is_match for item in results)
    print(f"已写入 {len(results)} 条匹配结果到 {output_path}；匹配成功 {matched} 条。")
    if args.save_structures:
        saved = sum(item.saved_candidate_path is not None for item in results)
        print(f"已保存 {saved} 个匹配结构。")
    success_formulas = len({(item.formula, item.reference_path) for item in results if item.is_match})
    fail_formulas = len({(item.formula, item.reference_path) for item in results}) - success_formulas
    print(f"已写入 success.csv：{success_path}（{success_formulas} 组）；fail.csv：{fail_path}（{fail_formulas} 组）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
