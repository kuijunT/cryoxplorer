"""CryoXplorer commands, loading scientific dependencies only for the chosen operation."""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path

COMMANDS = {
    "run": ("Search to a success target or replay frozen candidates.", None),
    "resume": ("Resume an existing immutable run.", None),
    "status": ("Inspect candidate progress and scheduler state.", None),
    "benchmark": ("Build a benchmark dataset.", "cryoxplorer.datasets.cli:main"),
    "dataset": ("Build a validated input dataset.", "cryoxplorer.datasets.dataset_cli:main"),
    "getref": ("Prepare reference structures.", "cryoxplorer.datasets.dataset_cli:getref_main"),
    "select": ("Select converged structures from an explicit run.", "cryoxplorer.evaluation.selection_cli:main"),
    "match": ("Match committed generation or converged relaxation structures against references.", "cryoxplorer.evaluation.matching_cli:main"),
}


def build_parser():
    parser = argparse.ArgumentParser(prog="cryox", description="CryoXplorer structure search workflows")
    parser.add_argument("--version", action="version", version="cryoxplorer 0.2.0")
    subs = parser.add_subparsers(dest="command")
    for name, (description, _) in COMMANDS.items():
        subs.add_parser(name, add_help=False, help=description)
    return parser


def _workflow_args(command, argv):
    parser = argparse.ArgumentParser(prog=f"cryox {command}")
    if command == "run":
        from cryoxplorer.relaxation.config import PRESETS

        inputs = parser.add_mutually_exclusive_group(required=True)
        inputs.add_argument("--formula", action="append")
        inputs.add_argument("--csv", type=Path, action="append")
        parser.add_argument("--run-dir", type=Path, help="Control directory; defaults to OUTPUT/.workflow/ID")
        parser.add_argument("--output-dir", type=Path, default=Path("data/airss_structures"),
                            help="Public formula structure root (default: data/airss_structures)")
        parser.add_argument("--seed-cell", type=Path, help="Override AIRSS YAML seed_cell")
        parser.add_argument("--input-candidates", type=Path)
        from cryoxplorer.generation.registry import GENERATORS

        parser.add_argument("--generator", choices=tuple(GENERATORS), default="airss")
        parser.add_argument("--generator-config", type=Path,
                            help="Algorithm YAML; defaults to cryoxplorer/config/GENERATOR.yaml")
        parser.add_argument("--generate-only", action="store_true")
        parser.add_argument("--num-structures", type=int,
                            help="AIRSS attempts (default 1); TCSP retained candidates (default all)")
        parser.add_argument("--topn", type=int, help="TCSP template formula count (default 10)")
        parser.add_argument("--chunk-size", type=int, default=1)
        parser.add_argument("--candidate-timeout", type=float, default=600)
        parser.add_argument("--max_running_time", type=float, help="Total seconds per formula")
        parser.add_argument("--backend", choices=tuple(PRESETS), default="symmetrix")
        parser.add_argument("--calculator")
        parser.add_argument("--model", type=Path)
        parser.add_argument("--optimizer", choices=("FIRE", "BFGS"), default="FIRE")
        parser.add_argument("--fmax", type=float, default=0.1)
        parser.add_argument("--max-iterations", type=int, default=200)
        parser.add_argument("--pressure", type=float, default=0.001)
        threads = parser.add_mutually_exclusive_group()
        threads.add_argument("--omp-threads", type=int, default=None)
        threads.add_argument("--auto-threads", action="store_true")
        parser.add_argument("--mkl-threads", type=int, default=1)
        parser.add_argument("--device", default="cpu",
                            help="cpu/cuda for Symmetrix; cpu/cuda/cuda:N for torch_sim (default: cpu)")
        parser.add_argument("--batch-size", type=int, default=1)
        parser.add_argument("--keep-trajectories", action="store_true")
        parser.add_argument("--ap-executable", default="ap")
    else:
        parser.add_argument("run_dir", type=Path)
    if command in {"run", "resume"}:
        parser.add_argument("--executor", choices=("local", "slurm"), default="local")
        parser.add_argument("--workers", type=int, default=1)
        parser.add_argument("--dry-run", action="store_true")
        for option in ("partition", "account", "time", "mem", "gres", "exclude", "activate-script"):
            parser.add_argument("--" + option)
        parser.add_argument("--cpus-per-task", type=int)
        parser.add_argument("--array-batch-size", type=int, default=1001)
        parser.add_argument("--max-retries", type=int, default=2)
        parser.add_argument("--sbatch", default="sbatch")
    parser.add_argument("--squeue", default="squeue")
    parser.add_argument("--sacct", default="sacct")
    if command == "status":
        parser.add_argument("--json", action="store_true")
        parser.add_argument("--watch", action="store_true",
                            help="Observe progress until stopped; Ctrl-C exits only watch")
    parser.add_argument("--no-progress", action="store_true", help="Disable progress rendering")
    args = parser.parse_args(argv)
    if command == "status" and args.json and args.watch:
        parser.error("--json and --watch cannot be combined")
    return args


def _workflow_main(command, argv):
    from cryoxplorer.records import read_run
    from cryoxplorer.slurm.status import status

    args = _workflow_args(command, argv)
    if command == "status":
        if args.watch:
            from cryoxplorer.progress import watch_status

            return watch_status(args.run_dir, no_progress=args.no_progress, squeue=args.squeue, sacct=args.sacct)
        state = status(args.run_dir, squeue=args.squeue, sacct=args.sacct)
        if args.json:
            print(json.dumps(state, ensure_ascii=False, indent=2))
        else:
            for task in state["tasks"]:
                print(f"{task['formula']}: {task.get('display_status', task['status'])} converged={task.get('converged', 0)} "
                      f"attempted={task.get('attempted', 0)} reason={task.get('reason', '')}")
        return 0
    if args.workers < 1:
        raise ValueError("workers must be positive")
    scheduling = (args.partition, args.account, args.time, args.mem, args.gres, args.exclude,
                  args.activate_script, args.cpus_per_task)
    if args.executor == "local" and any(value is not None for value in scheduling):
        raise ValueError("Scheduler resource options require --executor slurm")
    slurm_options = None
    if args.executor == "slurm":
        from cryoxplorer.slurm.execution import SlurmOptions

        slurm_options = SlurmOptions(
            partition=args.partition, account=args.account, time_limit=args.time, memory=args.mem,
            cpus_per_task=args.cpus_per_task, gres=args.gres, exclude=args.exclude,
            activation_script=args.activate_script, array_batch_size=args.array_batch_size,
            max_retries=args.max_retries, sbatch=args.sbatch, squeue=args.squeue, sacct=args.sacct,
        )
    if command == "run":
        from cryoxplorer.relaxation.config import RelaxationConfig, get_relaxation_config
        from cryoxplorer.workflow import RunOptions, prepare_run

        if args.model is not None and args.calculator is not None:
            raise ValueError("Specify model or calculator, not both")
        settings = dict(optimizer=args.optimizer, fmax=args.fmax, max_iterations=args.max_iterations,
                        pressure_gpa=args.pressure,
                        omp_num_threads=args.omp_threads if args.omp_threads is not None else 1,
                        mkl_num_threads=args.mkl_threads, device=args.device, batch_size=args.batch_size,
                        keep=args.keep_trajectories)
        if args.generate_only:
            config = RelaxationConfig("ase", "ase:unused", omp_num_threads=settings["omp_num_threads"],
                                      mkl_num_threads=settings["mkl_num_threads"])
        else:
            config = (RelaxationConfig(args.backend, args.calculator, **settings) if args.calculator is not None
                      else get_relaxation_config(
                          args.backend, model=args.model.resolve() if args.model else None, **settings))
        automatic = args.auto_threads
        if automatic and args.executor == "slurm":
            if args.cpus_per_task is None:
                raise ValueError("Slurm auto-threads requires --cpus-per-task")
            from dataclasses import replace

            config = replace(config, omp_num_threads=args.cpus_per_task)
            automatic = False
        if slurm_options is not None and slurm_options.cpus_per_task is not None:
            if slurm_options.cpus_per_task < max(config.omp_num_threads, config.mkl_num_threads):
                raise ValueError("Slurm CPU allocation is smaller than the effective thread budget")
        options = RunOptions(num_structures=args.num_structures,
                             chunk_size=args.chunk_size, candidate_timeout=args.candidate_timeout,
                             max_running_time=args.max_running_time)
        root = prepare_run(
            args.run_dir, config, options, formulas=args.formula, csv_paths=args.csv, seed_cell=args.seed_cell,
            input_candidates=args.input_candidates, ap_executable=args.ap_executable,
            generator=args.generator, generator_config=args.generator_config, topn=args.topn,
            generate_only=args.generate_only, workers=args.workers, auto_threads=automatic, output_dir=args.output_dir,
        )
        print(f"Prepared run: {root}", flush=True)
        print(f"Structures: {read_run(root)['spec']['output_dir']}", flush=True)
    else:
        root = args.run_dir.expanduser().resolve()
        record = read_run(root)
        if record.get("imported"):
            raise ValueError("Imported runs are read-only; create a replay run instead")
    if args.executor == "slurm":
        from cryoxplorer.slurm.execution import submit

        submit(root, args.workers, slurm_options, dry_run=args.dry_run)
        return 0
    if args.dry_run:
        print("Local preview only; no worker started")
        return 0
    from cryoxplorer.execution import execute_local

    return 0 if execute_local(root, args.workers, no_progress=args.no_progress) else 1


def main(argv=None):
    parser = build_parser()
    args, remaining = parser.parse_known_args(argv)
    if args.command is None:
        if remaining:
            parser.error(f"Unrecognized arguments: {' '.join(remaining)}")
        parser.print_help()
        return 0
    try:
        _, target = COMMANDS[args.command]
        if target is None:
            return _workflow_main(args.command, remaining)
        if callable(target):
            return target(remaining)
        module, function = target.split(":")
        original_prog = sys.argv[0]
        try:
            sys.argv[0] = f"cryox {args.command}"
            return getattr(importlib.import_module(module), function)(remaining)
        finally:
            sys.argv[0] = original_prog
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
