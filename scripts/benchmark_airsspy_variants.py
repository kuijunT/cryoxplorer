"""Isolated AIRSSpy experiments. Never imported by the production worker.

Run with python -m scripts.benchmark_airsspy_variants SOURCE FRESH_DIR under
Slurm or explicitly bound to a local CPU set with --local-seconds.
Each variant launches a new AP interpreter with process-local probes.
The input order includes size changes, two chemical systems and A-B-A repeats.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import time
import weakref
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cryoxplorer.ap import prepare_symmetrix_cache
from cryoxplorer.optimization.cache import private_dir, versions
from cryoxplorer.optimization.planning import split_attempts
from cryoxplorer.relaxation.config import get_relaxation_config
from cryoxplorer.store import atomic_bytes, digest, parse_res, write_json
from scripts.benchmark_compute_stages import MODEL_SHA, SIZES
from scripts.compute_trace import APTrace

VARIANTS = ("native", "reuse", "local", "final", "release")
LIFECYCLE = ("native", "finalize", "reuse_finalize")
SHUTDOWN_TEST = ("native", "interrupted", "finalize")


def _deadline(local_seconds: int | None, *, parallel: bool) -> float:
    """Keep direct runs explicitly bounded, without overriding a scheduler's clock."""
    if not os.getenv("SYMMETRIX_JIT_CACHE"):
        raise RuntimeError("Need an isolated JIT directory")
    if os.getenv("SLURM_JOB_ID"):
        if local_seconds is not None:
            raise ValueError("Cannot override the Slurm allocation with --local-seconds")
        return int(os.environ["SLURM_JOB_END_TIME"]) - 90
    if local_seconds is None:
        raise RuntimeError("Need a Slurm allocation or an explicit --local-seconds budget")
    if local_seconds <= 0:
        raise ValueError("Local time budget must be positive")
    if len(os.sched_getaffinity(0)) != (4 if parallel else 1):
        raise ValueError("Use taskset to select one CPU, or four CPUs with --parallel")
    return time.time() + local_seconds


class _InjectedExit(SystemExit):
    """Stop one disposable child after its first synchronized force evaluation."""


def _finalize_owned_backend(native) -> dict:
    """A disposable process may finalize only its own idle Kokkos instance."""
    if not native or not native._kokkos_is_initialized():
        return {"finalized": False, "reason": "not_initialized"}
    live = native._kokkos_live_object_count()
    if live:
        return {"finalized": False, "reason": "evaluators_alive", "live": live}
    native._finalize_kokkos()
    return {"finalized": not native._kokkos_is_initialized(), "live": live}


class VariantTrace(APTrace):
    """Temporarily alter one independent variable in this disposable AP only."""

    def __init__(self, variant: str, scratch: Path):
        super().__init__()
        self.variant = variant
        self.scratch = scratch
        self.pool = {}
        self.calculators = weakref.WeakSet()
        self.reused = 0

    def _relaxation(self, module):
        super()._relaxation(module)
        resolve = module._resolve_calculator

        def calculator(spec, **kwargs):
            # A different set of elements must get an independent model mapping.
            key = (spec, json.dumps(kwargs, sort_keys=True, default=str))
            if key in self.pool:
                calc = self.pool[key]
                calc.reset()
                if calc.results or calc.atoms is not None:
                    raise ValueError("Calculator reset left ASE state behind")
                self.reused += 1
            else:
                calc = resolve(spec, **kwargs)
                self.calculators.add(calc)
                if self.variant in {"reuse", "reuse_finalize"}:
                    self.pool[key] = calc
            return calc

        module._resolve_calculator = calculator

    def _fire(self, cls):
        super()._fire(cls)
        original = cls.__init__

        def init(optimizer, *args, **kwargs):
            if self.variant == "final":
                kwargs["trajectory"] = None
            elif self.variant == "local":
                kwargs["trajectory"] = str(self.scratch / Path(kwargs["trajectory"]).name)
            original(optimizer, *args, **kwargs)

        cls.__init__ = init

    def _calculator(self, cls):
        super()._calculator(cls)
        if self.variant == "interrupted":
            evaluate = cls.calculate

            def interrupt(*args, **kwargs):
                evaluate(*args, **kwargs)
                raise _InjectedExit(78)

            cls.calculate = interrupt

    def finish(self):
        """Capture live ASE objects, with optional finalization only in dedicated children."""
        before = len(self.calculators)
        lifecycle = {}
        if self.variant in {"release", "reuse", "finalize", "reuse_finalize", "interrupted"}:
            self.pool.clear()
            gc.collect()
        if self.variant in {"finalize", "reuse_finalize", "interrupted"}:
            loader = sys.modules.get("symmetrix.backend_loader")
            if self.calculators:
                raise RuntimeError("Live calculators at process exit")
            lifecycle = _finalize_owned_backend(getattr(loader, "_native_module", None))
        rows = self.rows
        data = {
            "samples": self.samples,
            "steps": {r["native"]: r.get("steps") for r in rows if r["name"] == "fire"},
            "calculators": sum(r["name"] == "calculator" for r in rows),
            "reuses": self.reused,
            "live_before": before,
            "live_after": len(self.calculators),
            "lifecycle": lifecycle,
            "rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
            "timing": {
                stage: sum(r["wall"] for r in rows if r["name"] == stage)
                for stage in ("candidate", "calculator", "trajectory", "jit", "extract")
            },
            "jit_builds": sum(r["name"] == "jit" and r.get("status") == "built" for r in rows),
        }
        atomic_bytes(Path("endpoints.json"), json.dumps(data, default=lambda x: x.tolist(), allow_nan=False).encode())


def _ap(variant: str, scratch: Path):
    """This code is reachable only in the short-lived experiment child."""
    local = os.getenv("CRYOX_VARIANT_LOCAL") == "1" and len(os.sched_getaffinity(0)) <= 4
    if variant not in VARIANTS + LIFECYCLE + SHUTDOWN_TEST or not (os.getenv("SLURM_JOB_ID") or local):
        raise RuntimeError("Only run the experiment within the benchmark allocation")
    if getattr(sys.modules.get("symmetrix.backend_loader"), "_native_module", None) is not None:
        raise RuntimeError("This test requires a fresh process without an inherited backend")
    trace = VariantTrace(variant, scratch)
    sys.meta_path.insert(0, trace)
    sys.argv = ["ap", *sys.argv[4:]]
    interrupted = False
    try:
        from airsspy.cli import cli

        cli()
    except _InjectedExit:
        # Let the optimizer traceback release all native objects before shutdown.
        interrupted = True
    finally:
        trace.finish()
    if interrupted:
        raise SystemExit(78)


def _inputs(source: Path, root: Path):
    from ase.build import bulk
    from ase.io import write

    data = json.loads((source / "inputs.json").read_text())
    model = Path(data["model"])
    if digest(model) != MODEL_SHA:
        raise ValueError("Wrong checkpoint")
    cells = []
    for size in SIZES:
        files = sorted((source / "inputs" / size / "Si/generation").glob("*.cell"))
        if len(files) != 10 or [digest(p) for p in files] != data["hashes"][size]:
            raise ValueError("Reference Si inputs changed")
        cells.append(files)
    library = private_dir(root / "library")
    salt = root / "NaCl.cell"
    atoms = bulk("NaCl", "rocksalt", a=5.64)
    atoms.positions[0, 1] += 0.03
    write(salt, atoms, format="castep-cell")
    sequence = [p for group in zip(*cells, strict=True) for p in group]
    sequence.extend([cells[0][0], salt, cells[0][0], salt])
    for index, path in enumerate(sequence):
        shutil.copyfile(path, library / f"sample-{index:03d}.cell")
    return model, library


def differences(reference, probe):
    """Compare endpoint arrays with strict absolute tolerances in ASE units."""
    import numpy as np

    maxima = {"energy": 0.0, "forces": 0.0, "stress": 0.0}
    if set(reference) != set(probe) or not reference:
        raise ValueError("Different calculation endpoints")
    for name in reference:
        for phase in ("initial", "final"):
            for prop in maxima:
                a, b = (np.asarray(d[name][phase][prop]) for d in (reference, probe))
                if a.shape != b.shape or not a.size or not np.isfinite(a).all() or not np.isfinite(b).all():
                    raise ValueError("Nonfinite or incompatible scientific output")
                maxima[prop] = max(maxima[prop], float(np.max(np.abs(a - b))))
    return maxima


def _run(path, model, library, variant, device, deadline, *, cpus=()):
    path.mkdir(mode=0o700)
    shutil.copytree(library, path / "inputs")
    config = get_relaxation_config("symmetrix", model=model, device=device, omp_num_threads=len(cpus) or 1)
    env = config.environment()
    if not os.getenv("SLURM_JOB_ID"):
        env["CRYOX_VARIANT_LOCAL"] = "1"
    env["AIRSSPY_SYMMETRIX_CACHE"] = str(path.parent / "models")
    prepare_symmetrix_cache(env, path)
    with tempfile.TemporaryDirectory() as local:
        argv = [
            sys.executable,
            "-m",
            "scripts.benchmark_airsspy_variants",
            "--child",
            variant,
            local,
            "run",
            "relax",
            "--cell",
            "inputs/*.cell",
            "--walltime-buffer",
            "0",
            "--code",
            "ml",
            "--keep",
            "--workdir",
            str(path),
            *config.command_options(),
        ]
        if cpus:
            taskset = shutil.which("taskset")
            if not taskset:
                raise RuntimeError("Validation requires taskset")
            argv = [taskset, "--cpu-list", ",".join(map(str, cpus)), *argv]
        started = time.monotonic()
        with (path / "ap.log").open("xb") as stream:
            result = subprocess.run(
                argv,
                cwd=path,
                env=env,
                stdout=stream,
                stderr=subprocess.STDOUT,
                timeout=max(1, deadline - time.time()),
                check=False,
            )
        seconds = time.monotonic() - started
        files = list(Path(local).glob("*.traj")) + list(path.glob("*.traj"))
        trajectory_bytes = sum(f.stat().st_size for f in files)
    log = (path / "ap.log").read_text(errors="replace")
    row: dict = dict(
        variant=variant,
        exit_code=result.returncode,
        elapsed=seconds,
        trajectory_bytes=trajectory_bytes,
        kokkos_error=any(
            "kokkos" in s.lower() and any(t in s.lower() for t in ("error", "abort", "finaliz", "fail"))
            for s in log.splitlines()
        ),
    )
    if (path / "endpoints.json").exists():
        data = json.loads((path / "endpoints.json").read_text())
        row.update({k: v for k, v in data.items() if k != "samples"})
        out = {}
        for f in sorted(library.glob("*.cell")):
            res = path / (f.stem + ".res")
            if not res.is_file() or not (path / (f.stem + ".extxyz")).is_file():
                continue
            out[f.stem] = parse_res(res, f.stem)
        row["outputs"] = out
        row["complete"] = (
            set(out) == set(data["samples"]) == set(row["steps"]) == {p.stem for p in library.glob("*.cell")}
        )
    return row


def _validation_groups(cuda: bool):
    """Change CPU masks and AP batch boundaries while keeping one process per GPU."""
    if cuda:
        return [(1, 2, 5), (1, 4, 10)]
    return [(4, 1, 5), (2, 2, 10), (1, 4, 10)]


def _validate_parallel(root, model, library, cuda, deadline):
    """Compare every endpoint against one serial reference. Never benchmark with these probes on."""
    cpus = sorted(os.sched_getaffinity(0))
    allocated = os.getenv("SLURM_CPUS_PER_TASK") if os.getenv("SLURM_JOB_ID") else str(len(cpus))
    if len(cpus) < 4 or allocated != "4":
        raise ValueError("Parallel validation requires a step bound to four CPUs")
    paths = sorted(library.glob("*.cell"))
    control = json.loads((root / "native/metrics.json").read_text())
    reference = json.loads((root / "native/endpoints.json").read_text())["samples"]
    device = "cuda" if cuda else "cpu"

    def validate(part, bounds, threads, batch, label):
        lease = cpus[part * threads : (part + 1) * threads]
        lo, hi = bounds
        observed = []
        for start in range(lo - 1, hi, batch):
            if time.time() + 10 > deadline:
                raise TimeoutError("Allocation ending before a complete validation")
            case = root / f"{label}-{part}-{start:03d}"
            source = private_dir(root / "slices" / case.name)
            for cell in paths[start : min(start + batch, hi)]:
                shutil.copyfile(cell, source / cell.name)
                if digest(cell) != digest(source / cell.name):
                    raise ValueError("Input changed while preparing validation")
            row = _run(case, model, source, "native", device, deadline, cpus=lease)
            if row["exit_code"] or not row.get("complete"):
                raise RuntimeError(f"Incomplete validation at {case.name}")
            samples = json.loads((case / "endpoints.json").read_text())["samples"]
            deviations = differences({key: reference[key] for key in samples}, samples)
            consistent = max(deviations.values()) <= 1e-10 and all(
                row["outputs"][key] == control["outputs"][key] and row["steps"][key] == control["steps"][key]
                for key in samples
            )
            row.update(variant=label, part=part, cpus=lease, deltas=deviations, consistent=consistent)
            write_json(case / "metrics.json", row)
            if not consistent:
                raise ValueError(f"Scientific mismatch at {case.name}")
            observed.extend(samples)
        return observed

    for workers, width, size in _validation_groups(cuda):
        label = f"w{workers}-t{width}-b{size}"
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(validate, part, bounds, width, size, label)
                for part, bounds in enumerate(split_attempts(len(paths), workers))
            ]
            names = [name for future in futures for name in future.result()]
        if sorted(names) != sorted(reference):
            raise ValueError("Duplicate or missing validation endpoint")
        print(label, len(names), "matched", flush=True)


def main():
    """Validate A-B-A transitions against the native path before considering any use."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--cuda", action="store_true")
    parser.add_argument("--local-seconds", type=int, help="Direct execution time limit, requires CPU binding")
    variant = parser.add_mutually_exclusive_group()
    variant.add_argument("--lifecycle", action="store_true", help="Test Kokkos shutdown in a fresh AP process only")
    variant.add_argument("--shutdown-test", action="store_true", help="Interrupt a force call and check a fresh retry")
    variant.add_argument("--parallel", action="store_true", help="Compare all endpoints across CPU masks and batches")
    args = parser.parse_args()
    deadline = _deadline(args.local_seconds, parallel=args.parallel)
    if args.cuda and (not os.getenv("CUDA_VISIBLE_DEVICES") or "," in os.environ["CUDA_VISIBLE_DEVICES"]):
        raise RuntimeError("Expected one allocated CUDA device")
    if (args.lifecycle or args.shutdown_test) and not args.cuda:
        raise ValueError("Explicit lifecycle experiments are intended for CUDA only")
    if versions()["airsspy"] != "0.1.4" or versions()["symmetrix-xl"] != "0.1.1":
        raise RuntimeError("Recheck internal APIs before testing another backend version")
    root = args.destination.absolute()
    root.mkdir(mode=0o700)
    model, library = _inputs(args.source, root)
    names = sorted(library.glob("*.cell"))
    write_json(
        root / "environment.json",
        dict(
            node=os.uname().nodename,
            job=os.getenv("SLURM_JOB_ID"),
            local_seconds=args.local_seconds,
            affinity=sorted(os.sched_getaffinity(0)),
            versions=versions(),
            model=MODEL_SHA,
            inputs=[digest(x) for x in names],
        ),
    )
    warm = private_dir(root / "warm")
    for path in (names[0], names[-1]):
        shutil.copyfile(path, warm / path.name)
    ref = {}
    variants = SHUTDOWN_TEST if args.shutdown_test else LIFECYCLE if args.lifecycle else VARIANTS
    if args.parallel:
        variants = ("native",)
    for label in ("warmup", *variants):
        if time.time() + 60 > deadline:
            raise TimeoutError("Allocation ending before a complete comparison")
        row = _run(
            root / label,
            model,
            warm if label == "warmup" or args.shutdown_test else library,
            "native" if label == "warmup" else label,
            "cuda" if args.cuda else "cpu",
            deadline,
        )
        write_json(root / label / "metrics.json", row)
        if label == "native":
            ref = row
        if ref and row.get("complete") and ref.get("complete"):
            endpoints = [json.loads((root / k / "endpoints.json").read_text())["samples"] for k in ("native", label)]
            deltas = differences(*endpoints)
            row.update(
                deltas=deltas,
                consistent=all(v <= 1e-10 for v in deltas.values())
                and ref["outputs"] == row["outputs"]
                and ref["steps"] == row["steps"],
            )
            write_json(root / label / "metrics.json", row)
        print(label, {k: v for k, v in row.items() if k not in {"steps", "outputs"}}, flush=True)
        if label == "interrupted":
            if (
                row["exit_code"] != 78
                or row.get("outputs")
                or not row.get("lifecycle", {}).get("finalized")
                or row["kokkos_error"]
            ):
                raise RuntimeError("Unexpected result on controlled failure")
            continue
        if not row.get("complete") or row["exit_code"]:
            raise RuntimeError(f"{label} has incomplete evidence. Inspect ap.log before continuing")
        if label != "warmup" and not row["consistent"]:
            raise ValueError(f"Scientific mismatch in {label}")
        if args.shutdown_test and label == "finalize" and row["kokkos_error"]:
            raise RuntimeError("Retry after controlled failure was inconsistent")
    if args.parallel:
        _validate_parallel(root, model, library, args.cuda, deadline)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        _ap(sys.argv[2], Path(sys.argv[3]))
    else:
        main()
