"""CryoXplorer commands, loading scientific dependencies only for the chosen operation."""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path
from uuid import uuid4

from cryoxplorer import __version__
from cryoxplorer.cli_utils import cli_errors

COMMANDS = {
    "agent": ("Serve the workbench over standard input and output.", "cryoxplorer.agent:main"),
    "run": ("Generate structures, optionally relax, or replay frozen candidates.", None),
    "calibration": ("Inspect or cancel an existing calibration by ID.", "cryoxplorer.optimization.trials:main"),
    "resume": ("Resume an existing immutable run.", None),
    "status": ("Inspect candidate progress and scheduler state.", None),
    "benchmark": ("Build a benchmark dataset.", "cryoxplorer.datasets.benchmark_cli:main"),
    "dataset": ("Build a validated input dataset.", "cryoxplorer.datasets.dataset_cli:main"),
    "getref": ("Prepare reference structures.", "cryoxplorer.datasets.dataset_cli:getref_main"),
    "select": ("Select converged structures from an explicit run.", "cryoxplorer.evaluation.selection_cli:main"),
    "match": (
        "Match committed generation or converged relaxation structures against references.",
        "cryoxplorer.evaluation.matching_cli:main",
    ),
}


def build_parser():
    parser = argparse.ArgumentParser(prog="cryox", description="CryoXplorer structure search workflows")
    parser.add_argument("--version", action="version", version=f"cryoxplorer {__version__}")
    subs = parser.add_subparsers(dest="command")
    for name, (description, _) in COMMANDS.items():
        subs.add_parser(name, add_help=False, help=description)
    return parser


def _workflow_args(command, argv):
    parser = argparse.ArgumentParser(
        prog=f"cryox {command}",
        epilog=(
            "Default ROOT: CSV actual parent, otherwise explicit AIRSS seed parent (not replay), otherwise "
            "launch directory. Local CSV runs are sequential; Slurm --workers applies per run, so total "
            "concurrency may add up."
        )
        if command == "run"
        else None,
    )
    if command == "run":
        from cryoxplorer.relaxation.config import PRESETS

        inputs = parser.add_mutually_exclusive_group(required=True)
        inputs.add_argument("--formula", action="append")
        inputs.add_argument(
            "--task-config", type=Path, help="Versioned generation-task YAML; modes depend on Generator"
        )
        inputs.add_argument(
            "--csv", type=Path, action="append", help="Repeat for independent runs, each rooted at its CSV parent"
        )
        parser.add_argument(
            "--run-dir", type=Path, help="Control directory; default ROOT/runs/ID; multi-CSV: container/ID"
        )
        parser.add_argument(
            "--output-dir", type=Path, help="Structure root; default ROOT/outputs/ID; multi-CSV: container/ID"
        )
        parser.add_argument("--seed-cell", type=Path, help="Override AIRSS YAML seed_cell")
        parser.add_argument("--input-candidates", type=Path)
        from cryoxplorer.generation.registry import GENERATORS

        parser.add_argument("--generator", choices=tuple(GENERATORS), default="airss")
        parser.add_argument(
            "--generator-config", type=Path, help="Algorithm YAML; defaults to cryoxplorer/config/GENERATOR.yaml"
        )
        parser.add_argument(
            "--generate-only", action="store_true", help="Explicit generation-only mode (default without --backend)"
        )
        parser.add_argument(
            "--num-structures", type=int, help="AIRSS attempts (default 1); TCSP retained candidates (default all)"
        )
        parser.add_argument("--topn", type=int, help="TCSP template formula count (default 10)")
        parser.add_argument("--chunk-size", type=int)
        parser.add_argument("--candidate-timeout", type=float, default=600)
        parser.add_argument("--max_running_time", type=float, help="Total seconds per formula")
        parser.add_argument("--backend", choices=tuple(PRESETS), help="Enable relaxation with this backend")
        parser.add_argument("--calculator")
        parser.add_argument("--model", type=Path)
        parser.add_argument("--optimizer", choices=("FIRE", "BFGS"))
        parser.add_argument("--fmax", type=float)
        parser.add_argument("--max-iterations", type=int)
        parser.add_argument("--pressure", type=float)
        threads = parser.add_mutually_exclusive_group()
        threads.add_argument("--omp-threads", type=int, default=None)
        threads.add_argument("--auto-threads", action="store_true")
        parser.add_argument("--mkl-threads", type=int)
        parser.add_argument("--device", help="cpu/cuda for Symmetrix; cpu/cuda/cuda:N for torch_sim (default: cpu)")
        parser.add_argument("--batch-size", type=int)
        parser.add_argument("--keep-trajectories", action="store_true", default=None)
        parser.add_argument("--ap-executable", default="ap")
        parser.add_argument(
            "--auto-optimize", action="store_true", help="Plan AIRSS + Symmetrix workers and adaptive batches"
        )
        parser.add_argument("--cpu-budget", type=int, help="Total logical CPUs across all active workers")
        parser.add_argument(
            "--gpu-budget",
            type=int,
            help="Total GPUs, one per worker. Multiple GPUs require experimental Slurm support",
        )
        trial = parser.add_mutually_exclusive_group()
        trial.add_argument(
            "--calibrate", action="store_true", help="Compare one actual input per system before searching"
        )
        trial.add_argument("--calibration-id", help="Use a matching completed trial from this workspace")
        parser.add_argument(
            "--calibration-time", type=int, help="Total calibration seconds excluding queue (default 600)"
        )
    else:
        parser.add_argument("run_dir", type=Path)
    if command in {"run", "resume"}:
        parser.add_argument("--executor", choices=("local", "slurm"), default="local")
        parser.add_argument("--workers", type=int)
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
        parser.add_argument(
            "--watch", action="store_true", help="Observe progress until stopped; Ctrl-C exits only watch"
        )
    parser.add_argument("--no-progress", action="store_true", help="Disable progress rendering")
    args = parser.parse_args(argv)
    if command == "run":
        if not args.auto_optimize and (
            args.calibrate
            or args.calibration_id is not None
            or args.calibration_time is not None
            or args.cpu_budget is not None
            or args.gpu_budget is not None
        ):
            parser.error("Resource budgets and calibration require --auto-optimize")
        if args.auto_optimize:
            # Check parsed options so argparse abbreviations and --key=value are covered.
            manual = (args.workers, args.omp_threads, args.mkl_threads, args.chunk_size, args.cpus_per_task)
            if args.auto_threads or any(value is not None for value in manual):
                parser.error("--auto-optimize cannot be combined with manual worker, thread or chunk settings")
            if not args.cpu_budget or args.cpu_budget < 1:
                parser.error("--auto-optimize requires a positive --cpu-budget")
            if args.task_config or args.generator != "airss" or args.backend != "symmetrix":
                parser.error("Automatic execution requires AIRSS + Symmetrix")
            if len(args.csv or []) > 1:
                parser.error("Use one CSV per automatic experiment to share a single resource budget")
            if args.calibration_time is not None and (not args.calibrate or not 1 <= args.calibration_time <= 86400):
                parser.error("--calibration-time requires --calibrate and a budget of 1–86400 seconds")
        if args.chunk_size is None:
            args.chunk_size = 1
        if args.mkl_threads is None:
            args.mkl_threads = 1
    if command in {"run", "resume"}:
        args.workers_explicit = args.workers is not None
        if not args.workers_explicit:
            args.workers = 1
    if command == "status" and args.json and args.watch:
        parser.error("--json and --watch cannot be combined")
    return args


def _build_slurm_options(args):
    scheduling = (
        args.partition,
        args.account,
        args.time,
        args.mem,
        args.gres,
        args.exclude,
        args.activate_script,
        args.cpus_per_task,
    )
    if args.executor == "local" and any(value is not None for value in scheduling):
        raise ValueError("Scheduler resource options require --executor slurm")
    if args.executor != "slurm":
        return None
    from cryoxplorer.slurm.execution import SlurmOptions

    return SlurmOptions(
        partition=args.partition,
        account=args.account,
        time_limit=args.time,
        memory=args.mem,
        cpus_per_task=args.cpus_per_task,
        gres=args.gres,
        exclude=args.exclude,
        activation_script=args.activate_script,
        array_batch_size=args.array_batch_size,
        max_retries=args.max_retries,
        sbatch=args.sbatch,
        squeue=args.squeue,
        sacct=args.sacct,
    )


def _relaxation_config(args, slurm_options):
    from dataclasses import replace

    from cryoxplorer.relaxation.config import RelaxationConfig, get_relaxation_config

    if args.model is not None and args.calculator is not None:
        raise ValueError("Specify model or calculator, not both")
    if args.generate_only and args.backend is not None:
        raise ValueError("--generate-only conflicts with --backend")
    if args.input_candidates is not None and args.backend is None:
        raise ValueError("--input-candidates requires an explicit --backend")
    relaxation = {
        "optimizer": args.optimizer,
        "fmax": args.fmax,
        "max_iterations": args.max_iterations,
        "pressure_gpa": args.pressure,
        "device": args.device,
        "batch_size": args.batch_size,
        "keep": args.keep_trajectories,
    }
    if args.backend is None and (
        args.model is not None or args.calculator is not None or any(value is not None for value in relaxation.values())
    ):
        raise ValueError("Relaxation options require an explicit --backend")
    settings = {key: value for key, value in relaxation.items() if value is not None}
    settings.update(
        omp_num_threads=args.omp_threads if args.omp_threads is not None else 1, mkl_num_threads=args.mkl_threads
    )
    generate_only = args.backend is None
    if generate_only:
        config = RelaxationConfig("ase", "ase:unused", **settings)
    else:
        config = (
            RelaxationConfig(args.backend, args.calculator, **settings)  # type: ignore[arg-type]
            if args.calculator is not None
            else get_relaxation_config(
                args.backend,  # type: ignore[arg-type]
                model=args.model.expanduser().resolve() if args.model else None,
                **settings,
            )
        )
    automatic = args.auto_threads
    if automatic and args.executor == "slurm":
        if args.cpus_per_task is None:
            raise ValueError("Slurm auto-threads requires --cpus-per-task")
        config = replace(config, omp_num_threads=args.cpus_per_task)
        automatic = False
    if slurm_options is not None and slurm_options.cpus_per_task is not None:
        if slurm_options.cpus_per_task < max(config.omp_num_threads, config.mkl_num_threads):
            raise ValueError("Slurm CPU allocation is smaller than the effective thread budget")
    return config, generate_only, automatic


def _plan_runs(args, seed, generate_only, cwd):
    from cryoxplorer.generation.registry import generator_kind
    from cryoxplorer.inputs import read_inputs
    from cryoxplorer.workflow import validate_run_paths

    csvs = [path.expanduser().resolve() for path in args.csv or []]
    if len(set(csvs)) != len(csvs):
        raise ValueError("Duplicate CSV actual path")
    if seed is not None and args.input_candidates is None and generator_kind(args.generator) == "seed":
        if not seed.read_bytes():
            raise ValueError("Empty generation template")
    requests = []
    mode = "replay" if args.input_candidates is not None else "generate" if generate_only else "search"
    for csv in csvs or [None]:
        names, rows, _ = read_inputs(
            args.formula,
            [csv] if csv else None,
            preserve_raw=args.input_candidates is None and generator_kind(args.generator) == "candidates",
        )
        if rows and "original_formula" in rows[0]:
            originals = {}
            for row in rows:
                previous = originals.setdefault(row["formula"], row["original_formula"])
                if previous != row["original_formula"]:
                    raise ValueError("Different original formulas normalize to the same generation task")
        task_root = (
            csv.parent
            if csv
            else (
                seed.parent
                if seed is not None and mode != "replay" and generator_kind(args.generator) == "seed"
                else cwd
            )
        )
        run_id = uuid4().hex
        output = args.output_dir.expanduser().absolute() if args.output_dir is not None else None
        control = args.run_dir.expanduser().absolute() if args.run_dir is not None else None
        if len(csvs) > 1:
            output = output / run_id if output is not None else None
            control = control / run_id if control is not None else None
        control, output = validate_run_paths(
            control or task_root / "runs" / run_id, output or task_root / "outputs" / run_id, names, mode
        )
        requests.append((csv, run_id, control, output, names))
    # Check interactions as well as each run's paths before publishing any run.
    for _, _, control, _, _ in requests:
        for _, _, _, output, names in requests:
            if any(control == output / name or control.is_relative_to(output / name) for name in names):
                raise ValueError("Control directory must be outside public formula directories")
    return csvs, requests


def _automatic(request, args, scheduler):
    """Share the same calibration and planning implementation as the workbench."""
    import time
    from dataclasses import replace

    from cryoxplorer.optimization import trials
    from cryoxplorer.optimization.planning import automatic_options
    from cryoxplorer.workflow.request import plan_run

    settings = dict(
        cpu_budget=args.cpu_budget, gpu_budget=args.gpu_budget or 0, calibration_id=args.calibration_id or ""
    )
    opt = automatic_options(settings, scheduler)
    request = replace(request, optimization=opt)
    base = request.destination.parent
    workspace = base.parent if base.name == "runs" else base
    if args.calibrate and not args.dry_run:
        uid = uuid4().hex
        print(f"Calibration {uid} in {trials.location(workspace, uid)}", flush=True)
        state = trials.start(workspace, uid, request, args.calibration_time or 600, scheduler=scheduler)
        try:
            previous = None
            while state["status"] not in trials.TERMINAL:
                marker = (state["status"], state["examined"])
                if marker != previous:
                    print(f"Calibration {state['status']} {state['completed']}/{state['total']}", flush=True)
                    previous = marker
                time.sleep(1)
                state = trials.status(workspace, uid)
        except KeyboardInterrupt:
            trials.cancel(workspace, uid)
            raise
        print(json.dumps(state, ensure_ascii=False), flush=True)
        request = replace(request, optimization=replace(opt, calibration_id=uid))
    request = trials.attach(workspace, request, scheduler)
    _, manifest, _ = plan_run(request)
    plan = manifest["spec"]["optimization"]
    print(
        f"Automatic: {plan['concurrent']} concurrent workers, CPU ≤ {plan['cpu_budget']}, GPU ≤ {plan['gpu_budget']}",
        flush=True,
    )
    if args.dry_run:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        print("Preview only. Calibration and search have not started.")
    return request


def _workflow_main(command, argv):
    from cryoxplorer.records import read_run
    from cryoxplorer.slurm.status import status

    cwd = Path.cwd()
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
                print(
                    f"{task.get('task_id', task.get('formula'))}: {task.get('display_status', task['status'])} converged={task.get('converged', 0)} "
                    f"attempted={task.get('attempted', 0)} reason={task.get('reason', '')}"
                )
        return 0
    if args.workers < 1:
        raise ValueError("workers must be positive")
    slurm_options = _build_slurm_options(args)
    if command == "run":
        from cryoxplorer.workflow import RunOptions, RunRequest, prepare_run

        config, generate_only, automatic = _relaxation_config(args, slurm_options)
        options = RunOptions(
            num_structures=args.num_structures,
            chunk_size=args.chunk_size,
            candidate_timeout=args.candidate_timeout,
            max_running_time=args.max_running_time,
        )
        if args.task_config is not None:
            forbidden = {"--generator", "--generator-config", "--topn", "--seed-cell", "--input-candidates"}
            if any(token.split("=", 1)[0] in forbidden for token in argv):
                raise ValueError(
                    "--task-config owns generator and conditions; do not combine generator/seed/replay flags"
                )
            root = prepare_run(
                RunRequest(
                    config=config,
                    destination=args.run_dir,
                    options=options,
                    task_config=args.task_config,
                    ap_executable=args.ap_executable,
                    generate_only=generate_only,
                    workers=args.workers,
                    auto_threads=automatic,
                    output_dir=args.output_dir,
                )
            )
            print(f"Prepared run: {root}", flush=True)
            print(f"Structures: {read_run(root)['spec']['output_dir']}", flush=True)
            return _execute_run(root, args, slurm_options)
        seed = args.seed_cell.expanduser().resolve() if args.seed_cell is not None else None
        csvs, requests = _plan_runs(args, seed, generate_only, cwd)
        if len(csvs) > 1 and args.executor == "slurm":
            print("Each CSV submits an independent run; --workers applies per run and total concurrency may add up.")
        result = 0
        for csv, run_id, control, output, _ in requests:
            if csv is not None:
                print(f"CSV: {csv}", flush=True)
            request = RunRequest(
                config=config,
                destination=control,
                options=options,
                formulas=args.formula,
                csv_paths=[csv] if csv else None,
                seed_cell=seed,
                input_candidates=args.input_candidates,
                ap_executable=args.ap_executable,
                generator=args.generator,
                generator_config=args.generator_config,
                topn=args.topn,
                generate_only=generate_only,
                workers=args.workers,
                auto_threads=automatic,
                output_dir=output,
                run_id=run_id,
            )
            if args.auto_optimize:
                request = _automatic(request, args, slurm_options)
                if args.dry_run:
                    continue
            root = prepare_run(request)
            print(f"Prepared run: {root}", flush=True)
            print(f"Structures: {read_run(root)['spec']['output_dir']}", flush=True)
            result = max(result, _execute_run(root, args, slurm_options))
        return result
    else:
        root = args.run_dir.expanduser().resolve()
        record = read_run(root)
        if record["spec"].get("optimization") and args.workers_explicit:
            raise ValueError("Cannot override the frozen automatic worker plan")
        if record.get("imported"):
            raise ValueError("Imported runs are read-only; create a replay run instead")
    return _execute_run(root, args, slurm_options)


def _execute_run(root, args, slurm_options):
    if args.executor == "slurm":
        from cryoxplorer.slurm.execution import submit

        submit(root, args.workers, slurm_options, dry_run=args.dry_run)
        return 0
    if args.dry_run:
        print("Local preview only; no worker started")
        return 0
    from cryoxplorer.execution import execute_local

    return 0 if execute_local(root, args.workers, no_progress=args.no_progress) else 1


@cli_errors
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


if __name__ == "__main__":
    raise SystemExit(main())
