"""Reproduce the Si performance study in isolated Slurm allocations.

Prepare once with 'prepare ROOT --source RUN', then run 'cpu ROOT' and
'gpu ROOT' via Slurm. ROOT must be a new private directory outside the
original run. Only the Slurm worker and its AP children execute calculations.
"""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from importlib import metadata
from pathlib import Path

MODEL_SHA = "01bfe22100139f424713cf921144e5509cbe353d67aa9fa1be9c6e1e0ed35845"
SEED_SHA = "4610d7b1173105b492ca43f2c9862e8909021697a765c8bf6cc7cb88a4ad4b0f"
SIZES = ("small", "16", "64")
RNG_SEED = 20261217
THREADS = ((1, 1), (2, 1), (4, 1), (4, 4))
# AIRSSpy 0.1.4 run relax checks this buffer before *each* frozen input.
REPLAY_BUFFER_S = 300


class AllocationEnding(TimeoutError):
    """Too little allocation time remains to safely start another benchmark."""


def read(path):
    """Read a JSON control file."""
    return json.loads(path.read_text())


def save(path, data):
    """Write private benchmark metadata exactly once."""
    with path.open("x") as f:
        json.dump(data, f, indent=2, allow_nan=False)


def digest(path):
    """Return the SHA-256 digest of a file."""
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def checked(path, expected):
    """Reject changes to the original study or staged inputs."""
    if not path.is_file() or path.is_symlink() or digest(path) != expected:
        raise ValueError(f"Missing, unsafe or modified file: {path}")
    return path


def crystals():
    """Generate periodic diamond Si cells with small symmetric strain and displacements in Å."""
    import numpy as np
    from ase.build import bulk

    rng = np.random.default_rng(RNG_SEED)
    for size in SIZES[1:]:
        base = bulk("Si", "diamond", a=5.43, cubic=size == "64").repeat((2, 2, 2))
        for _ in range(10):
            atoms = base.copy()
            strain = rng.normal(0, 0.01, (3, 3))
            atoms.set_cell(base.cell @ (np.eye(3) + (strain + strain.T) / 2), scale_atoms=True)
            atoms.positions += rng.normal(0, 0.05, atoms.positions.shape)
            lines = ["%BLOCK LATTICE_CART"]
            lines += [" ".join(f"{x:.15f}" for x in v) for v in atoms.cell]
            lines += ["%ENDBLOCK LATTICE_CART", "%BLOCK POSITIONS_FRAC"]
            lines += ["Si " + " ".join(f"{x:.15f}" for x in v) for v in atoms.get_scaled_positions()]
            lines += ["%ENDBLOCK POSITIONS_FRAC", ""]
            yield size, "\n".join(lines)


def prepare(root, source):
    """Snapshot verified generation files. Never use a pre-existing target."""
    source = source.resolve()
    record = read(source / "run.json")
    spec = record["spec"]
    output = Path(spec["output_dir"]) / "Si"
    if source in root.parents or output.parent in root.parents:
        raise ValueError("Benchmark directory overlaps original data")
    model = checked(Path(next(iter(spec["model_hashes"]))), MODEL_SHA)
    seed = checked(source / "inputs/seed.cell", SEED_SHA)
    entries = sorted((read(p) for p in (source / "Si/records").glob("a*.json")), key=lambda x: x["attempt"])
    if [e["attempt"] for e in entries] != list(range(1, 11)):
        raise ValueError("Expected exactly ten Si attempts")
    root.mkdir(mode=0o700, parents=True)
    shutil.copyfile(seed, root / "seed.cell")
    hashes = {s: [] for s in SIZES}

    def stage(size, content):
        path = root / "inputs" / size / "Si/generation" / f"Si-{len(hashes[size]) + 1:03d}.cell"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        hashes[size].append(digest(path))

    for entry in entries:
        checked(output / entry["result_path"], entry["result_sha256"])
        stage("small", checked(output / entry["input_path"], entry["input_sha256"]).read_bytes())
    for size, content in crystals():
        stage(size, content.encode())
    for size in SIZES:
        folder = root / "inputs" / (size + "x10") / "Si/generation"
        folder.mkdir(parents=True)
        for i in range(100):
            shutil.copyfile(
                root / "inputs" / size / "Si/generation" / f"Si-{i % 10 + 1:03d}.cell", folder / f"Si-{i + 1:03d}.cell"
            )
    ap = root / "ap-profile"
    ap.write_text(f"#!{sys.executable}\nfrom scripts.compute_trace import profile_ap\nprofile_ap()\n")
    ap.chmod(0o700)
    save(
        root / "inputs.json",
        dict(
            model=str(model),
            source=str(source),
            hashes=hashes,
            seed=SEED_SHA,
            model_sha256=MODEL_SHA,
            original=entries,
            progress=read(source / "Si/progress.json"),
            relaxation=spec["relaxation"],
            software=record["software"],
            rng=RNG_SEED,
        ),
    )


def cache_keys(group):
    """Cold model and cold JIT can be varied independently after A1."""
    return ("m2" if group == "A3" else "m1", "j2" if group == "A2" else "j1")


def check_allocation(partition):
    """Require the explicitly requested Slurm partition, CPU set, and GPU count."""
    env = os.environ
    if not env.get("SLURM_JOB_ID") or env.get("SLURM_JOB_PARTITION") != partition:
        raise RuntimeError(f"Run via Slurm on {partition}")
    if int(env.get("SLURM_CPUS_PER_TASK", "0")) != 4 or len(os.sched_getaffinity(0)) != 4:
        raise RuntimeError(f"Expected 4 allocated processors, got {os.sched_getaffinity(0)}")
    if partition == "gpu" and len([v for v in env.get("CUDA_VISIBLE_DEVICES", "").split(",") if v]) != 1:
        raise RuntimeError("Exactly one visible GPU is required")


def worker(path):
    """Time the real request, worker, AP dispatch and commits in a fresh process."""
    from scripts.compute_trace import Trace

    trace = Trace()
    case = read(path / "case.json")
    check_allocation(case["partition"])
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[: case["omp"]])
    root = path.parents[1]
    inputs = read(root / "inputs.json")
    with trace.span("configure"):
        from cryoxplorer.relaxation.config import get_relaxation_config
        from cryoxplorer.workflow import loop
        from cryoxplorer.workflow.request import RunOptions, RunRequest, create_run

        config = get_relaxation_config(
            "symmetrix",
            model=inputs["model"],
            device=case["device"],
            omp_num_threads=case["omp"],
            mkl_num_threads=case["mkl"],
        )
        scientific = {
            k: v for k, v in config.to_dict().items() if k not in ("device", "omp_num_threads", "mkl_num_threads")
        }
        if any(inputs["relaxation"][k] != v for k, v in scientific.items()):
            raise ValueError("Original scientific parameters changed")
        search = case["search"]
        size = case["size"]
        long = case["count"] == 100
        run = create_run(
            RunRequest(
                destination=path / "run",
                output_dir=path / "output",
                config=config,
                options=RunOptions(
                    num_structures=case["count"],
                    chunk_size=case["chunk"],
                    candidate_timeout=600,
                    max_running_time=case["limit"],
                ),
                formulas=["Si"],
                seed_text=checked(root / "seed.cell", SEED_SHA).read_text() if search else None,
                input_candidates=None if search else root / "inputs" / (size + "x10" if long else size),
                ap_executable=str(root / "ap-profile") if case["profile"] else "ap",
            )
        )
        spec = read(run / "run.json")["spec"]
        if spec["model_hashes"] != {inputs["model"]: MODEL_SHA}:
            raise ValueError("MACE model changed")
        if not search and [r["sha256"] for r in spec["libraries"]["Si"]] != inputs["hashes"][size] * (
            10 if long else 1
        ):
            raise ValueError("Fixed inputs or order changed")
    if case["profile"]:
        for name in ("verify_assets", "_prepare_batch", "_ingest", "checkpoint"):
            trace.wrap(loop, name, name.strip("_"))
        trace.wrap(loop.ap, "execute", "dispatch")
    with trace.span("worker"):
        progress = loop.run_formula(run, "Si")
    save(path / "worker.json", dict(rows=trace.rows, progress=progress))


def probe(command):
    """Record program versions, tolerating unavailable optional diagnostics."""
    if not shutil.which(command[0]):
        return ""
    result = subprocess.run(command, capture_output=True, text=True, timeout=15, check=False)
    return result.stdout.strip()


def environment():
    """Record only relevant hardware, toolchain, and package versions."""
    versions = {}
    for name in ("ase", "airsspy", "symmetrix", "symmetrix-xl", "torch", "numpy", "mace-torch", "cryoxplorer"):
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    return dict(
        node=platform.node(),
        kernel=platform.release(),
        python=platform.python_version(),
        cpus=sorted(os.sched_getaffinity(0)),
        cpu=next(
            v.split(":")[-1].strip()
            for v in Path("/proc/cpuinfo").read_text().splitlines()
            if v.startswith("model name")
        ),
        job=os.environ["SLURM_JOB_ID"],
        software=versions,
        compiler=probe(["c++", "--version"]).splitlines()[:1],
        gpu=probe(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"]),
        cuda=probe(["nvcc", "--version"]),
        cuda_visible=os.getenv("CUDA_VISIBLE_DEVICES"),
        buildcell=shutil.which("buildcell"),
    )


def sample_gpu(pid):
    """Count only memory held by descendants of this worker, never other GPU jobs."""
    ids = {str(pid)}
    todo = [str(pid)]
    while todo:
        current = todo.pop()
        try:
            children = Path(f"/proc/{current}/task/{current}/children").read_text().split()
        except (FileNotFoundError, ProcessLookupError):
            continue
        todo.extend(children)
        ids.update(children)
    result = probe(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"])
    return sum(int(v) for row in result.splitlines() for p, v in [row.split(", ")] if p in ids and v.isdigit())


def execute(path, cache, case):
    """Start one run with a separate model, JIT and CUDA cache namespace."""
    path.mkdir()
    save(path / "case.json", case)
    model, jit = cache_keys(case["group"])
    cache = cache / case["device"]
    cache.mkdir(exist_ok=True)
    cuda = cache / ("cuda-" + jit)
    cuda.mkdir(exist_ok=True)
    env = dict(
        os.environ,
        BENCH_TRACE=str(path / "ap.jsonl"),
        AIRSSPY_SYMMETRIX_CACHE=str(cache / model),
        SYMMETRIX_JIT_CACHE=str(cache / jit),
        CUDA_CACHE_PATH=str(cuda),
        XDG_CACHE_HOME=str(cache / "xdg"),
    )
    start = time.perf_counter()
    samples = []
    with subprocess.Popen(
        [sys.executable, "-m", "scripts.benchmark_compute_stages", "worker", str(path)], env=env
    ) as proc:
        if case["device"] == "cuda":
            while proc.poll() is None:
                try:
                    proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    samples.append([time.perf_counter() - start, sample_gpu(proc.pid)])
        code = proc.wait()
    elapsed = time.perf_counter() - start
    save(path / "timing.json", dict(start=start, elapsed=elapsed, exit=code, vram_mib=samples))
    if code:
        raise RuntimeError(f"Worker failed: {path}")
    result = read(path / "worker.json")["progress"]
    print(path.name, round(elapsed, 3), result, flush=True)
    if result["status"] == "FAILED" or (
        not result["converged"] and (case["group"].startswith("A") or case["group"] == "Warm" or result["failed"])
    ):
        raise RuntimeError(f"No usable results: {path}")
    return result


def fastest(results):
    """Select by converged structures per elapsed worker second."""
    usable = {
        k: v["converged"] / v["wall_seconds"]
        for k, v in results.items()
        if v.get("status", "DONE") == "DONE" and v["converged"] and v["wall_seconds"] > 0
    }
    if not usable:
        raise ValueError("No successful configuration")
    return max(usable, key=lambda k: usable[k])


def previous_progress(previous, label):
    """Reuse only complete CPU cases from a prior allocation of this study."""
    path = previous / label
    if not (path / "worker.json").is_file() or not (path / "timing.json").is_file():
        return None
    case = read(path / "case.json")
    progress = read(path / "worker.json")["progress"]
    if case["partition"] != "normal" or case["device"] != "cpu":
        raise ValueError("Unexpected continuation device")
    if read(path / "timing.json")["exit"] != 0 or progress["status"] != "DONE":
        return None
    if progress["attempted"] != case["count"]:
        raise ValueError(f"Incomplete previous case {label}")
    return progress


def matrix(job, cache, device, deadline, *, confirm=False, previous=None):
    """Prioritize fixed comparisons over long throughput runs. Never resubmit."""
    partition = "normal" if device == "cpu" else "gpu"
    warm = False

    def run(group, *, size="small", threads=(1, 1), count=10, chunk=1, profile=True, search=False, target=device):
        nonlocal warm
        label = f"{group}-{size}-t{threads[0]}{threads[1]}-b{chunk}-{'airss' if search else 'fixed'}-{'trace' if profile else 'plain'}"
        if previous is not None and group != "Warm":
            prior = previous_progress(previous, label)
            if prior is not None:
                return prior
            if group.startswith("A"):
                raise ValueError("Cold-start matrix must be complete before continuing")
            if not warm:
                run("Warm", count=1)
                warm = True
        remaining = deadline - time.time()
        if remaining < 90:
            raise AllocationEnding(f"Stopping before {label} to stay inside the allocation")
        limit = min(600 if count == 100 else 1500, int(remaining) - 30)
        print("Starting", label, flush=True)
        return execute(
            job / label,
            cache,
            dict(
                partition=partition,
                device=target,
                group=group,
                size=size,
                omp=threads[0],
                mkl=threads[1],
                count=count,
                chunk=chunk,
                profile=profile,
                search=search,
                limit=limit,
            ),
        )

    if confirm:
        if device != "cuda":
            raise ValueError("The paired confirmation requires the GPU partition")
        # A new job and empty private caches. Switch device and sample order
        # to reduce sensitivity to load drift on the same physical node.
        for target in ("cuda", "cpu"):
            run(f"AR-{target}", target=target, count=1)
        for n, sizes in enumerate((SIZES, SIZES[::-1]), 1):
            for i, size in enumerate(sizes):
                for target in ("cpu", "cuda") if (n + i) % 2 else ("cuda", "cpu"):
                    run(f"DR{n}-{target}", target=target, size=size, chunk=10, profile=False)
        return

    for group in ("A1", "A2", "A3", "A4a", "A4b", "A4c"):
        run(group, count=1)
    batch = {}
    for i, chunk in enumerate((1, 2, 5, 10)):
        for search in (False, True):
            for profile in (True, False) if i % 2 == 0 else (False, True):
                result = run(f"B{i + 1}", chunk=chunk, profile=profile, search=search)
                if not search and not profile:
                    batch[chunk] = result
    chunk = fastest(batch)
    winners = {}
    for i, size in enumerate(SIZES):
        scores = {}
        for j, threads in enumerate(THREADS if device == "cpu" else THREADS[:1]):
            for profile in (False, True) if (i + j) % 2 else (True, False):
                result = run(
                    f"C{j + 1}" if device == "cpu" else "D", size=size, threads=threads, chunk=chunk, profile=profile
                )
                if not profile:
                    scores[threads] = result
        winners[size] = fastest(scores)
    if device == "cuda":
        for size in SIZES:
            run("Dcpu", target="cpu", size=size, chunk=chunk, count=2)
    for size in SIZES:
        run("E", size=size, threads=winners[size], count=100, chunk=chunk, profile=False)


def main():
    """Prepare inputs or execute a Slurm study on one partition."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "cpu", "gpu", "worker"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--confirm", action="store_true", help="Repeat cold starts and pair CPU/CUDA on one GPU node")
    parser.add_argument(
        "--continue-cpu", type=int, help="Continue an earlier CPU matrix after a short backfill allocation"
    )
    args = parser.parse_args()
    os.umask(0o077)
    root = args.root.resolve()
    if args.command == "prepare":
        if args.source is None:
            parser.error("prepare requires --source")
        prepare(root, args.source)
    elif args.command == "worker":
        worker(root)
    else:
        check_allocation("normal" if args.command == "cpu" else "gpu")
        previous = None
        if args.continue_cpu:
            if args.command != "cpu" or args.confirm:
                parser.error("--continue-cpu requires a CPU allocation")
            previous = root / f"cpu-{args.continue_cpu}"
            if read(previous / "environment.json")["node"] != platform.node():
                raise ValueError("Continue on the same CPU node for comparable measurements")
        job = root / (args.command + "-" + os.environ["SLURM_JOB_ID"])
        job.mkdir()
        env = environment()
        print(env, flush=True)
        save(job / "environment.json", env)
        with tempfile.TemporaryDirectory(prefix="cryox-bench-") as tmp:
            job_end = float(os.environ["SLURM_JOB_END_TIME"])
            deadline = min(time.time() + 110 * 60, job_end - REPLAY_BUFFER_S) - 30
            try:
                matrix(
                    job,
                    Path(tmp),
                    "cuda" if args.command == "gpu" else "cpu",
                    deadline,
                    confirm=args.confirm,
                    previous=previous,
                )
            except AllocationEnding as stop:
                save(job / "early-stop.json", dict(reason=str(stop)))
                print(stop, flush=True)


if __name__ == "__main__":
    main()
