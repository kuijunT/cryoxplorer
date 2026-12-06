"""Command-line interface for structure matching reports."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from cryoxplorer.evaluation.matching import (
    StructureMatchConfig,
    match_benchmark_csv,
    match_summary,
    save_matched_structures,
    write_formula_summary_csv,
    write_match_csv,
    write_match_split_csv,
)


def top_n(value: str) -> int | None:
    if value.lower() == "all":
        return None
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("--top-n 必须是正整数或 all") from error
    if number < 1:
        raise argparse.ArgumentTypeError("--top-n 必须是正整数或 all")
    return number


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Match committed generation/relaxation structures to references.")
    parser.add_argument("--csv", type=Path, help="Benchmark CSV containing formula and reference_cif.")
    parser.add_argument("--task-id", help="Restrict schema-4 matching to one task")
    parser.add_argument("--run", type=Path, required=True, help="Explicit workflow run directory.")
    parser.add_argument("--output", type=Path, required=True, help="Path for the matching-result CSV.")
    parser.add_argument(
        "--success-output", type=Path, help="Success-group CSV (default: OUTPUT directory/success.csv)."
    )
    parser.add_argument("--fail-output", type=Path, help="Fail-group CSV (default: OUTPUT directory/fail.csv).")
    parser.add_argument(
        "--structures-output-dir",
        type=Path,
        help="Copy matched structures into this directory; omit to save reports only.",
    )
    parser.add_argument(
        "--stage",
        choices=("generation", "relax", "both"),
        default="relax",
        help="Stage to match; relax uses converged results only (default: relax).",
    )
    parser.add_argument(
        "--top-n",
        type=top_n,
        default=None,
        metavar="N|all",
        help="Default: all. Positive N selects lowest-enthalpy candidates for --stage relax only.",
    )
    parser.add_argument("--ltol", type=float, default=0.2, help="Relative lattice tolerance (default: 0.2).")
    parser.add_argument("--stol", type=float, default=0.3, help="Site tolerance (default: 0.3).")
    parser.add_argument(
        "--angle-tolerance", type=float, default=5.0, help="Angular tolerance in degrees (default: 5.0)."
    )
    args = parser.parse_args(argv)
    if args.stage != "relax" and args.top_n is not None:
        parser.error("数值 --top-n 仅用于 --stage relax；generation/both 必须使用 all。")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        config = StructureMatchConfig(ltol=args.ltol, stol=args.stol, angle_tolerance=args.angle_tolerance)
        output_path = args.output.expanduser().resolve()
        success_path = args.success_output or output_path.with_name("success.csv")
        fail_path = args.fail_output or output_path.with_name("fail.csv")
        summary_path = output_path.with_name("formula_summary.csv")
        paths = [path.expanduser().resolve() for path in (output_path, success_path, fail_path, summary_path)]
        if len(set(paths)) != len(paths):
            raise ValueError("主报告、success、fail 和 formula_summary 的路径必须不同。")
        results = match_benchmark_csv(
            csv_path=args.csv,
            run=args.run,
            n=args.top_n,
            config=config,
            stage=args.stage,
            **({"task_id": args.task_id} if args.task_id is not None else {}),
        )
        task_rows = None
        task_path = output_path.with_name("task_summary.csv")
        if any(item.task_id is not None for item in results):
            from cryoxplorer.evaluation.tasks import task_match_summary

            if task_path in paths:
                raise ValueError("task_summary.csv must differ from other report paths")
            task_rows = task_match_summary(results)
        if args.structures_output_dir is not None:
            results = save_matched_structures(results, args.structures_output_dir)
        output_path = write_match_csv(results, output_path)
        success_path, fail_path = write_match_split_csv(results, success_path, fail_path)
        summary_path = write_formula_summary_csv(results, summary_path)
        if task_rows is not None:
            import csv

            with task_path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=tuple(task_rows[0]))
                writer.writeheader()
                writer.writerows(task_rows)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    matched = sum(item.is_match is True for item in results)
    print(f"已写入 {len(results)} 条匹配结果到 {output_path}；匹配成功 {matched} 条。")
    if args.structures_output_dir is not None:
        saved = sum(item.saved_candidate_path is not None for item in results)
        print(f"已保存 {saved} 个匹配结构。")
    summaries = match_summary(results)
    counts = {status: sum(row["status"] == status for row in summaries) for status in ("success", "fail", "unknown")}
    print(f"formula/阶段组：成功 {counts['success']}，失败 {counts['fail']}，未知 {counts['unknown']}。")
    print(f"成功/失败分组：{success_path}；{fail_path}；阶段汇总：{summary_path}。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
