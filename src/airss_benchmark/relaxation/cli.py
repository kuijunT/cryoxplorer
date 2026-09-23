"""Command-line interface for local AIRSSpy relaxation runs."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from airss_benchmark.relaxation.config import get_relaxation_config
from airss_benchmark.relaxation.runner import relax_formulas


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Relax frozen AIRSS candidates through ap run relax.")
    parser.add_argument(
        "--formula", action="append", required=True, help="Formula to relax; repeat for multiple formulas."
    )
    parser.add_argument("--structures-root", type=Path, default=Path("data/airss_structures"))
    parser.add_argument("--backend", choices=("torch_sim", "ase", "symmetrix"), default="torch_sim")
    parser.add_argument("--calculator", help="Override the preset AP ML calculator specification.")
    parser.add_argument("--optimizer", choices=("FIRE", "BFGS"))
    parser.add_argument("--fmax", type=float)
    parser.add_argument("--max-iterations", type=int)
    parser.add_argument("--pressure", type=float, help="External pressure in GPa.")
    parser.add_argument("--device", help="Torch device; only valid for torch_sim.")
    parser.add_argument("--batch-size", type=int, help="Torch-sim vectorized batch size.")
    parser.add_argument("--shard-size", type=int, help="Candidates per Slurm shard; recorded for reproducibility.")
    parser.add_argument("--max-workers", type=int, default=1, help="Concurrent formula-level AP processes.")
    parser.add_argument("--omp-threads", type=int)
    parser.add_argument("--mkl-threads", type=int)
    parser.add_argument("--symmetrix-cache", help="AIRSSpy Symmetrix model-conversion cache directory.")
    parser.add_argument(
        "--keep", action=argparse.BooleanOptionalAction, default=None,
        help="Keep all per-structure artifacts such as .extxyz and .traj; default keeps only .res."
    )
    parser.add_argument("--pack", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--singlepoint", action="store_true")
    parser.add_argument(
        "--retry-incomplete", action="store_true",
        help="Archive an incomplete deterministic run directory before rerunning with identical parameters."
    )
    parser.add_argument("--ap-executable", default="ap")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        config = get_relaxation_config(args.backend)
        option_names = {
            "calculator": "calculator", "optimizer": "optimizer", "fmax": "fmax",
            "max_iterations": "max_iterations", "pressure": "pressure_gpa", "device": "device",
            "batch_size": "batch_size", "shard_size": "shard_size", "omp_threads": "omp_num_threads",
            "mkl_threads": "mkl_num_threads",
            "symmetrix_cache": "symmetrix_cache", "keep": "keep", "pack": "pack"
        }
        overrides = {
            config_name: getattr(args, argument_name)
            for argument_name, config_name in option_names.items()
            if getattr(args, argument_name) is not None
        }
        if args.singlepoint:
            overrides["singlepoint"] = True
        config = replace(config, **overrides)
        results = relax_formulas(
            args.formula, args.structures_root, config, args.max_workers, args.ap_executable,
            retry_incomplete=args.retry_incomplete
        )
    except (OSError, RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0 if all(result.success for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
