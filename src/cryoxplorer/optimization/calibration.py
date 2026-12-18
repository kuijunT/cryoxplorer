"""Compare identical, independently relaxed inputs within one experimental budget."""

from __future__ import annotations

import json
import math
import os
import time
from dataclasses import replace
from pathlib import Path
from threading import Event

from cryoxplorer.agent import node
from cryoxplorer.candidates import inspect_input
from cryoxplorer.locking import file_lock
from cryoxplorer.optimization.cache import cache_root, fingerprint, private_dir, regular, versions
from cryoxplorer.optimization.planning import Automatic, assigned_gpu
from cryoxplorer.relaxation.config import RelaxationConfig
from cryoxplorer.store import artifact_path, atomic_bytes, candidate_records, digest, now, read_run, write_json
from cryoxplorer.workflow.loop import _run_formula_locked
from cryoxplorer.workflow.request import RunOptions, RunRequest, create_run

THREADS = (1, 2, 4)


def machine(cuda: bool, requested: str = "") -> dict:
    """Match device models and driver, never require matching serial numbers."""
    info = {"cpu": node._model(), "gpu": None}
    if cuda:
        info.update(gpu=assigned_gpu(requested), driver=node._read("/proc/driver/nvidia/version").splitlines()[:1])
    return info


def settings_with_limits(request: RunRequest, scheduler) -> RunRequest:
    """Resolve CPU costs imposed by Slurm, including minimum memory per allocated CPU."""
    from cryoxplorer.slurm.execution import allocation_floor, validate_allocation
    from cryoxplorer.workflow.request import plan_run

    opt = request.optimization
    if opt is None:
        raise ValueError("Calibration requires automatic execution")
    if bool(scheduler) != opt.slurm:
        raise ValueError("Mismatched automatic execution environment")
    if scheduler is None:
        return request
    _, manifest, _ = plan_run(request)
    plan = manifest["spec"]["optimization"]
    floor = allocation_floor(scheduler, plan["memory_per_worker"])
    validate_allocation({**plan, "min_cpus": floor}, scheduler)
    return replace(request, optimization=replace(opt, min_cpus=floor))


def signature(manifest: dict, scheduler) -> str:
    """Bind trial results to scientific settings, resources, device and runtime versions."""
    spec = manifest["spec"]
    plan = spec["optimization"]
    identity = {
        k: spec[k]
        for k in (
            "mode",
            "formulas",
            "generation_formulas",
            "generator",
            "seed_sha256",
            "relaxation",
            "candidate_timeout",
            "model_hashes",
            "libraries",
            "num_structures",
        )
    }
    return fingerprint(
        dict(
            spec=identity,
            software=manifest["software"],
            versions=versions(),
            limits=[plan["cpu_budget"], plan["gpu_budget"], plan["gpu_type"], plan["min_cpus"]],
            partition=getattr(scheduler, "partition", None),
            memory=getattr(scheduler, "memory", None),
            slurm=plan["slurm"],
        )
    )


def _profile_key(manifest: dict, hardware: dict, key: str, info: dict, widths: list[int]) -> str:
    spec = manifest["spec"]
    plan = spec["optimization"]
    return fingerprint(
        dict(
            version=2,
            task=key,
            actual=info,
            seed=spec["seed_sha256"],
            hardware=hardware,
            widths=widths,
            checkpoint=spec["model_hashes"],
            config=spec["relaxation"],
            versions=versions(),
            executable=spec["ap_executable"],
            software=manifest["software"],
            limits=[plan[k] for k in ("cpu_budget", "gpu_budget", "min_cpus", "slurm", "gpu_type")],
            timeout=spec["candidate_timeout"],
        )
    )


def _history(key: str, save: dict | None = None) -> dict | None:
    """An unavailable or corrupt optional history is a miss, never a reason to trust a guess."""
    try:
        folder = private_dir(cache_root() / "profiles")
        path = folder / (key + ".json")
        if save is not None:
            write_json(path, {"key": key, "sample": save, "sha256": fingerprint(save)})
            return None
        regular(path)
        data = json.loads(path.read_text())
        if data["key"] == key and data["sha256"] == fingerprint(data["sample"]):
            return data["sample"]
    except (OSError, TypeError, ValueError, KeyError):
        return None
    return None


def _compare(reference: dict, sample: dict) -> bool:
    """Check both endpoint tensors in eV, eV/Å, eV/Å³ and RES enthalpy in eV/atom."""
    import numpy as np

    if (
        sample["input"] != reference["input"]
        or sample["atoms"] != reference["atoms"]
        or sample["status"] != "CONVERGED"
        or reference["status"] != sample["status"]
        or not all(math.isfinite(r["enthalpy"]) for r in (sample, reference))
        or abs(sample["enthalpy"] - reference["enthalpy"]) > 1e-6
    ):
        return False
    before, after = reference["endpoints"], sample["endpoints"]
    if not before or not after or not before["dtype"] or before["dtype"] != after["dtype"]:
        return False
    shapes = {"energy": (), "forces": (sample["atoms"], 3), "stress": (6,)}
    for phase in ("initial", "final"):
        for field, shape in shapes.items():
            a, b = (np.asarray(x[phase][field], dtype=float) for x in (before, after))
            if (
                not a.size
                or a.shape != shape
                or b.shape != shape
                or not np.isfinite(a).all()
                or not np.isfinite(b).all()
                or not np.allclose(a, b, rtol=0, atol=1e-10)
            ):
                return False
    return True


def recommend(samples: list[dict], options: Automatic) -> dict:
    """Rank only complete, warm and scientifically consistent paired measurements."""
    expected = [n for n in THREADS if n <= options.cpu_budget]
    if sorted(row["threads"] for row in samples) != expected:
        raise ValueError("incomplete_controls")
    reference = samples[0]
    for row in samples:
        if not math.isfinite(row["seconds"]) or row["seconds"] <= 0 or not _compare(reference, row):
            raise ValueError("scientific_mismatch")
        if any(
            m["status"] not in {"hit", "cached"} or m.get("reason") in {"concurrent_build", "waited_for_builder"}
            for m in row["initialization"]
        ):
            raise ValueError("unequal_warmup")

    def cost(row):
        slots = options.cpu_budget // max(options.min_cpus, row["threads"])
        return row["seconds"] / min(slots, options.gpu_budget or slots)

    best = min(samples, key=cost)
    fastest = min(samples, key=lambda item: item["seconds"])
    return dict(
        threads=best["threads"],
        fastest=fastest["threads"],
        seconds=best["seconds"],
        rss_bytes=max(s["rss_bytes"] for s in samples),
        dtype=reference["endpoints"]["dtype"],
        atoms=reference["atoms"],
        input=reference["input"],
        measurements=[{k: v for k, v in s.items() if k != "endpoints"} for s in samples],
    )


def _run_one(base, name, spec, key, threads, stop: Event, deadline, *, seed=None, library=None):
    """Use the production runner in a fresh control/output tree for every measurement."""
    if stop.is_set() or time.monotonic() >= deadline:
        raise TimeoutError("budget")
    config = replace(RelaxationConfig(**spec["relaxation"]), omp_num_threads=threads, mkl_num_threads=1)
    request = RunRequest(
        config,
        destination=base / name / "control",
        output_dir=base / name / "output",
        options=RunOptions(
            1, candidate_timeout=spec["candidate_timeout"], max_running_time=max(0.001, deadline - time.monotonic())
        ),
        formulas=[key],
        seed_text=seed,
        input_candidates=library,
        ap_executable=spec["ap_executable"],
        generate_only=seed is not None,
    )
    root = create_run(request)
    run = read_run(root)
    if library and run["spec"]["model_hashes"] != spec["model_hashes"]:
        raise ValueError("model_changed")
    run.update(optimize=True, calibration=True)
    folder = root / key
    with file_lock(root / ".locks" / f"{key}.lock", blocking=False):
        status = _run_formula_locked(root, folder, key, run, stop)
    if stop.is_set() or time.monotonic() >= deadline:
        raise TimeoutError("budget")
    rows = candidate_records(folder)
    if status["status"] != "DONE" or not rows or rows[0]["status"] not in {"GENERATED", "CONVERGED", "NONCONVERGED"}:
        raise ValueError("trial_failed")
    return folder, rows[0]


def _input(base, spec, key, stop, deadline):
    if spec["mode"] == "replay":
        source = spec["libraries"][key][0]
        path, checksum = Path(source["path"]), source["sha256"]
    else:
        seed_path = base.parent / "seed.cell"
        if digest(seed_path) != spec["seed_sha256"]:
            raise ValueError("seed_changed")
        folder, row = _run_one(base, "generation", spec, key, 1, stop, deadline, seed=seed_path.read_text())
        path = artifact_path(folder, row["input_path"])
        checksum = row["input_sha256"]
    if path.is_symlink() or not path.is_file():
        raise ValueError("invalid_candidate")
    library = base / "library"
    target = library / key / "generation" / "sample.cell"
    atomic_bytes(target, path.read_bytes())
    if digest(target) != checksum:
        raise ValueError("input_changed")
    info, error = inspect_input(target, spec, key)
    if error:
        raise ValueError("invalid_candidate")
    return library, info, checksum


def _measure(folder, row, threads, checksum):
    if row["input_sha256"] != checksum:
        raise ValueError("input_changed")
    outcome = json.loads((folder / "measurement.json").read_text())
    endpoint = folder / "endpoints.json"
    return dict(
        input=checksum,
        threads=threads,
        seconds=outcome["elapsed_seconds"],
        cpu_seconds=outcome["cpu_seconds"],
        rss_bytes=int(outcome["peak_rss_mb"] * 2**20),
        atoms=row["atom_count"],
        status=row["status"],
        enthalpy=row["energy_ev"] / row["atom_count"],
        initialization=outcome.get("initialization", []),
        endpoints=json.loads(endpoint.read_text()) if endpoint.is_file() else None,
    )


def compare_system(base: Path, definition: dict, index: int, stop: Event, deadline: float) -> dict:
    """Generate once, warm separately, then replay the identical CELL in each CPU mask."""
    manifest = definition["manifest"]
    spec = manifest["spec"]
    key = spec["formulas"][index]
    plan = spec["optimization"]
    cpus = sorted(os.sched_getaffinity(0))
    widths = definition["widths"]
    if max(widths) > len(cpus):
        raise ValueError("CPU allocation is smaller than the trial")
    if digest(Path(spec["ap_executable"])) != manifest["software"]["ap_launcher_sha256"]:
        raise ValueError("launcher_changed")
    if versions() != definition["versions"] or any(digest(Path(p)) != h for p, h in spec["model_hashes"].items()):
        raise ValueError("model_or_versions_changed")
    hardware = machine(bool(plan["gpu_budget"]), plan["gpu_type"])
    library, info, checksum = _input(base, spec, key, stop, deadline)
    profile = _profile_key(manifest, hardware, key, info, widths)
    previous = _history(profile) if definition["reuse"] else None
    if previous:
        return {**previous, "source": "history", "sampled_input": checksum}
    options = Automatic(plan["cpu_budget"], plan["gpu_budget"], min_cpus=plan["min_cpus"])
    results = []
    try:
        for i, width in enumerate([1, *widths]):
            os.sched_setaffinity(0, cpus[:width])
            folder, row = _run_one(
                base, f"test-{width}" if i else "warmup", spec, key, width, stop, deadline, library=library
            )
            results.append(_measure(folder, row, width, checksum))
    finally:
        os.sched_setaffinity(0, cpus)
    if not _compare(results[0], results[1]):
        raise ValueError("warmup_mismatch")
    suggested = recommend(results[1:], options)
    suggested.update(
        warmup_seconds=results[0]["seconds"],
        warmup=results[0]["initialization"],
        hardware=hardware,
        source="measured",
        recorded=now(),
        profile=profile,
    )
    _history(profile, suggested)
    return suggested
