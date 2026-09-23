"""Command-line interface for generating AIRSS candidate structures."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from airss_benchmark.generation.generator import generate_formula


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate one frozen AIRSS candidate library for a formula.")
    parser.add_argument("--formula", required=True, help="Chemical formula and formula-directory name.")
    parser.add_argument("--count", type=int, required=True, help="Required total candidate count.")
    parser.add_argument("--seed-cell", type=Path, default=Path("ref_seed.cell"), help="Reference AIRSS seed cell.")
    parser.add_argument("--output-dir", type=Path, default=Path("data/airss_structures"))
    parser.add_argument("--ap-executable", default="ap")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.count < 1:
            raise ValueError("--count 必须大于 0。")
        existing_count = count_generated_cells(args.formula, args.output_dir)
        if existing_count >= args.count:
            print(f"{args.formula}：已有 {existing_count} 个候选，已达到目标 {args.count}，跳过生成。")
            return 0
        if existing_count:
            raise RuntimeError(
                f"{args.formula}：已有 {existing_count} 个候选，但未达到目标 {args.count}。"
                "为保护候选库，本命令不会自动追加，请先检查该目录。"
            )
        result = generate_formula(
            formula=args.formula,
            ref_seed_path=args.seed_cell,
            output_dir=args.output_dir,
            n_structures=args.count,
            ap_executable=args.ap_executable,
        )
        final_count = count_generated_cells(args.formula, args.output_dir)
        if not result.success or final_count < args.count:
            error = result.error or f"目标 {args.count} 个候选，实际只有 {final_count} 个。"
            print(f"error: {args.formula} 生成失败：{error}", file=sys.stderr)
            return 1
        print(f"{args.formula}：生成完成，候选总数 {final_count} → {result.generation_dir}")
        return 0
    except (OSError, RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


def count_generated_cells(formula: str, output_dir: Path) -> int:
    generation_dir = output_dir.resolve() / formula / "generation"
    prefix = f"{formula}-"
    if not generation_dir.is_dir():
        return 0
    return sum(
        1
        for path in generation_dir.glob("*.cell")
        if path.is_file() and path.name.startswith(prefix) and not path.name.endswith("-orig.cell")
    )


def _validate_formula(formula: str) -> None:
    if not formula or formula in {".", ".."} or "/" in formula or "\\" in formula or "\0" in formula:
        raise ValueError(f"formula 不能用作目录名：{formula!r}")


if __name__ == "__main__":
    raise SystemExit(main())
