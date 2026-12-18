"""Compare manual and automatic replay on the same Slurm node and fixed inputs.

Run under an allocated, CPU-bound Slurm step with a private test cache. Inputs
are prepared by benchmark_compute_stages. Never mutate the input library,
original runs, model checkpoint or the user's ordinary cache.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from cryoxplorer.agent import sampler
from cryoxplorer.agent.node import worker_hardware
from cryoxplorer.execution import execute_local
from cryoxplorer.optimization.cache import private_dir
from cryoxplorer.optimization.planning import Automatic
from cryoxplorer.relaxation.config import get_relaxation_config
from cryoxplorer.store import cached_progress, candidate_records, digest, read_run, write_json
from cryoxplorer.workflow.request import RunOptions, RunRequest, create_run
from scripts.benchmark_compute_stages import MODEL_SHA, SIZES


def matrix(cuda: bool):
    """Each case is (label, dataset, threads, manual chunk or zero, attempts)."""
    yield ("warmup", "small", 1, 1, 1)
    yield ("auto-warmup", "small", 1, 0, 1)
    yield ("one", "small", 1, 1, 10)
    yield ("adaptive", "small", 1, 0, 10)
    for size in SIZES:
        manual = [(f"fixed-{n}", size, n, 10, 10) for n in ((1,) if cuda else (1, 4))]
        automatic = ("budget", size, 4, 0, 10)
        for round_no in range(2):
            cases = [*manual, automatic]
            for label, dataset, n, batch, count in reversed(cases) if round_no else cases:
                yield f"{label}-{round_no}", dataset, n, batch, count


def _registration(root: Path, run: dict):
    """Register this fresh benchmark supervisor for the real workbench sampler."""
    uid = root.name
    control = root.parent.parent / ".cryoxplorer" / uid
    pid = os.getpid()
    entry = dict(
        id=uid,
        run_id=uid,
        run_dir=str(root),
        systems=["Si"],
        imported=False,
        settings={},
        config_hash=run["config_hash"],
    )
    process = dict(
        pid=pid,
        uid=os.getuid(),
        status="RUNNING",
        started=str(sampler._stat(pid)[1]),
        boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
    )
    write_json(control / "entry.json", entry)
    write_json(control / "process.json", process)
    return control / "resources"


def compare(path: Path, base: Path, case, cuda: bool, inputs: dict, end: float):
    """Measure the complete worker path, verifying candidate hashes and convergence."""
    label, size, n, batch, count = case
    config = get_relaxation_config(
        "symmetrix", model=inputs["model"], device="cuda" if cuda else "cpu", omp_num_threads=n if batch else 1
    )
    opt = None if batch else Automatic(n, int(cuda))
    monitored = label.startswith("monitor-on")
    uid = uuid4().hex
    request = RunRequest(
        config=config,
        run_id=uid,
        destination=path / "runs" / uid if label.startswith("monitor-") else path / "control",
        output_dir=path / "output",
        formulas=["Si"],
        input_candidates=base / "inputs" / size,
        options=RunOptions(count, batch or 1),
        optimization=opt,
    )
    root = create_run(request)
    run = read_run(root)
    if run["spec"]["model_hashes"] != {inputs["model"]: MODEL_SHA}:
        raise ValueError("Unexpected model checkpoint")
    if [s["sha256"] for s in run["spec"]["libraries"]["Si"]] != inputs["hashes"][size]:
        raise ValueError("Unexpected candidate library")
    resource_dir = _registration(root, run) if monitored else None
    begin, stamp = time.monotonic(), time.time()
    if not execute_local(root, no_progress=True, stop_requested=lambda: time.time() >= end):
        raise RuntimeError(f"Failed case {label} {size}. Inspect worker logs")
    elapsed = time.monotonic() - begin
    instances = []
    if resource_dir:
        instances = [json.loads(path.read_text()) for path in resource_dir.glob("*/*/summary.json")]
        if len(instances) != len(run["spec"]["optimization"]["units"]) or any(s["status"] != "DONE" for s in instances):
            raise RuntimeError("Missing or incomplete monitoring evidence")
    rows = candidate_records(root / "Si")
    progress = cached_progress(root / "Si")
    if [r["attempt"] for r in rows] != list(range(1, count + 1)):
        raise ValueError("Missing or duplicate attempts")
    if [r["input_sha256"] for r in rows] != inputs["hashes"][size][:count]:
        raise ValueError("Modified input detected")
    first = [datetime.fromisoformat(r["committed_at"]).timestamp() - stamp for r in rows if r["status"] == "CONVERGED"]
    return dict(
        label=label,
        size=size,
        cpus=n,
        cuda=cuda,
        batch=batch or "automatic",
        attempts=count,
        workers=len(run["spec"].get("optimization", {}).get("units", [1])),
        converged=progress["converged"],
        wall_s=elapsed,
        first_s=min(first, default=None),
        cpu_seconds=progress["cpu_seconds"],
        monitors=len(instances),
        run_id=run["run_id"],
        initialization=progress.get("performance", {}).get("initialization"),
        candidates=[
            {k: r.get(k) for k in ("attempt", "input_sha256", "energy_ev", "atom_count", "status")} for r in rows
        ],
    )


def main():
    """Stop before the scheduler deadline and preserve each complete case independently."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--cuda", action="store_true")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--latency", action="store_true", help="Interleave fixed and adaptive small Si trials")
    group.add_argument("--monitor", action="store_true", help="Compare workbench sampling on/off in four paired rounds")
    group.add_argument("--steady", action="store_true", help="Compare fixed and automatic long runs on one CPU")
    parser.add_argument("--cycles", type=int, default=1, help="Repeat the identical 10 Si inputs per round")
    args = parser.parse_args()
    if args.cycles < 1 or (args.cycles != 1 and not (args.monitor or args.steady)):
        parser.error("--cycles must be positive and only applies to --monitor or --steady")
    if args.steady and (args.cuda or args.cycles < 2):
        parser.error("--steady requires at least two cycles on a CPU")
    cpus = 1 if args.steady else 4
    if not os.getenv("SLURM_JOB_ID") or int(os.environ.get("SLURM_CPUS_PER_TASK", "0")) != cpus:
        raise RuntimeError(f"Use a Slurm allocation with {cpus} CPUs")
    if args.cuda and not os.getenv("CUDA_VISIBLE_DEVICES"):
        raise RuntimeError("CUDA test requires an assigned GPU")
    if not os.getenv("CRYOX_CACHE_DIR") or not os.getenv("SYMMETRIX_JIT_CACHE"):
        raise ValueError("Use private experimental CRYOX_CACHE_DIR and SYMMETRIX_JIT_CACHE")
    end = int(os.environ["SLURM_JOB_END_TIME"]) - 90
    inputs = json.loads((args.source / "inputs.json").read_text())
    if digest(Path(inputs["model"])) != MODEL_SHA:
        raise ValueError("Model digest mismatch")
    args.destination.mkdir(mode=0o700)
    root = private_dir(args.destination)
    os.environ["AIRSSPY_SYMMETRIX_CACHE"] = str(root / "manual-models")
    write_json(root / "node.json", dict(host=os.uname().nodename, job=os.environ["SLURM_JOB_ID"], **worker_hardware()))
    cases = list(matrix(args.cuda))
    source = args.source
    if args.latency:
        cases = cases[:2]
        compare_small = [("one", 1, 1), ("adaptive", 1, 0), ("fixed", 1, 10), ("fixed-4", 4, 10), ("budget", 4, 0)]
        for i in range(3):
            ordered = compare_small[i * 2 :] + compare_small[: i * 2]
            cases.extend((f"{label}-{i}", "small", n, batch, 10) for label, n, batch in ordered)
    if args.monitor or args.steady:
        if args.cycles > 1:
            source = root / "library"
            files = sorted((args.source / "inputs/small/Si/generation").glob("*.cell"))
            if [digest(p) for p in files] != inputs["hashes"]["small"] or len(files) != 10:
                raise ValueError("Invalid fixed inputs for monitoring")
            target = source / "inputs/small/Si/generation"
            target.mkdir(parents=True)
            for j, cell in enumerate(files * args.cycles):
                shutil.copyfile(cell, target / f"Si-{j + 1:06d}.cell")
            inputs["hashes"]["small"] *= args.cycles
    if args.steady:
        cases = cases[:2]
        for i in range(3):
            for label, batch in (("fixed", 10), ("adaptive", 0)) if i % 2 else (("adaptive", 0), ("fixed", 10)):
                cases.append((f"{label}-{i}", "small", 1, batch, 10 * args.cycles))
    if args.monitor:
        cases = [("monitor-warmup", "small", 4, 0, 4)]
        for i in range(4):
            for switch in ("on", "off") if i % 2 else ("off", "on"):
                cases.append((f"monitor-{switch}-{i}", "small", 4, 0, 10 * args.cycles))
    for case in cases:
        if end - time.time() < 60:
            print("Allocation ending. Remaining cases skipped.", flush=True)
            break
        output = root / f"{case[1]}-{case[0]}"
        result = compare(output, source, case, args.cuda, inputs, end)
        write_json(output / "metrics.json", result)
        print(case, result["wall_s"], result["first_s"], flush=True)


if __name__ == "__main__":
    main()
