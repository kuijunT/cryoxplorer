"""Freeze an opt-in AIRSS execution plan independent of scientific inputs."""

from __future__ import annotations

import heapq
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from cryoxplorer.agent import node

VERSION = 1
CHUNKS = (1, 2, 5, 10)


def multi_gpu_enabled() -> bool:
    """Only validation sites opt into Slurm multi-card scheduling until overlap is verified."""
    return os.environ.get("CRYOX_EXPERIMENTAL_MULTI_GPU") == "1"


@dataclass(frozen=True)
class Automatic:
    """Budgets are totals across active workers. Measurements are server-owned."""

    cpu_budget: int
    gpu_budget: int = 0
    slurm: bool = False
    gpu_type: str = ""
    calibration_id: str = ""
    recommendations: dict = field(default_factory=dict)
    calibration_cost: dict = field(default_factory=dict)
    min_cpus: int = 1

    def __post_init__(self):
        if type(self.cpu_budget) is not int or not 1 <= self.cpu_budget <= 65536:
            raise ValueError("Specify a positive total CPU budget")
        if type(self.gpu_budget) is not int or not 0 <= self.gpu_budget <= self.cpu_budget:
            raise ValueError("Invalid GPU budget")
        if not 1 <= self.min_cpus <= self.cpu_budget:
            raise ValueError("Slurm memory per task requires more CPUs than the CPU budget")
        if self.gpu_budget and self.slurm and not re.fullmatch(r"[a-zA-Z0-9_.-]+", self.gpu_type):
            raise ValueError("Select a specific Slurm GPU type, for example gpu:5090:1")


def gpu_type(gres: str | None) -> str:
    """Automatic Slurm GPU arrays request exactly one typed device per element."""
    match = re.fullmatch(r"gpu:([a-zA-Z0-9_.-]+):1", gres or "")
    if not match:
        raise ValueError("Automatic CUDA requires one typed GPU per task, such as gpu:5090:1")
    return match[1]


def local_limits() -> tuple[int, int | None]:
    """Whole visible CPUs and memory headroom in bytes, including cgroup limits."""
    limits = node._limits()
    cpus = len(os.sched_getaffinity(0))
    if limits["cpu_limit"] is not None:
        cpus = min(cpus, math.floor(limits["cpu_limit"]))
    available = []
    for line in node._read("/proc/meminfo").splitlines():
        if line.startswith("MemAvailable:"):
            available.append(int(line.split()[1]) * 1024)
    if limits["memory_limit"] is not None:
        available.append(max(0, limits["memory_limit"] - (limits["memory_current"] or 0)))
    return cpus, min(available, default=None)


def visible_devices() -> list[str]:
    """Preserve the inherited device mask, including physical UUIDs."""
    devices, problem = node._gpus()
    if problem or not devices:
        raise ValueError("No allocated CUDA devices visible")
    mask = os.environ.get("CUDA_VISIBLE_DEVICES")
    if mask is not None:
        tokens = [t.strip() for t in mask.split(",")]
        if len(set(tokens)) != len(tokens) or len(tokens) != len(devices):
            raise ValueError("Ambiguous GPU allocation")
        return tokens
    return [str(gpu["index"]) for gpu in devices]


def assigned_gpu(requested: str = "") -> str:
    """Require one allocated device and verify concrete GRES models on trials and searches."""
    devices, problem = node._gpus()
    mask = os.environ.get("CUDA_VISIBLE_DEVICES", "")
    if problem or len(devices) != 1 or not mask or "," in mask:
        raise ValueError("Expected exactly one visible assigned GPU")
    name = devices[0]["name"]
    normalized = re.sub("[^a-z0-9]", "", requested.lower())
    detected = re.sub("[^a-z0-9]", "", name.lower())
    if any(c.isdigit() for c in normalized) and normalized not in detected:
        raise ValueError("Allocated GPU type does not match the requested model")
    return name


def split_attempts(total: int, count: int) -> list[tuple[int, int]]:
    """Inclusive, one-based ranges. Earlier parts receive the remainder."""
    if not 1 <= count <= total:
        raise ValueError("Need one or more attempts per worker")
    q, r = divmod(total, count)
    return [(i * q + min(i, r) + 1, (i + 1) * q + min(i + 1, r)) for i in range(count)]


def _parallelism(widths, cpu, slots):
    left = cpu
    for n, width in enumerate(sorted(widths)):
        if n == slots or width > left:
            return n
        left -= width
    return len(widths)


def build_plan(spec: dict, options: Automatic) -> dict:
    """Allocate one worker per system before splitting independent attempts."""
    if (
        spec["generator"] != "airss"
        or spec["mode"] not in {"search", "replay"}
        or "tasks" in spec
        or spec["relaxation"]["backend"] != "symmetrix"
    ):
        raise ValueError("Automatic mode supports AIRSS + Symmetrix search and frozen replay")
    cuda = spec["relaxation"]["device"] == "cuda"
    if cuda != bool(options.gpu_budget):
        raise ValueError("CUDA needs a GPU budget; CPU runs cannot reserve GPUs")
    cpu, gpu = options.cpu_budget, options.gpu_budget
    if options.slurm and gpu > 1 and not multi_gpu_enabled():
        raise ValueError(
            "Slurm multi-GPU scaling is awaiting verification. Select one GPU or enable "
            "CRYOX_EXPERIMENTAL_MULTI_GPU=1 on the submission host for validation."
        )
    slots = min(cpu, gpu or cpu)
    peak = max((r.get("rss_bytes", 0) for r in options.recommendations.values()), default=0)
    # A 10-candidate CPU replay peaked at 2005 MiB in AP alone. Include
    # headroom for the worker, and use measured peaks if they require more.
    per_worker = max((4096 if gpu else 2560) << 20, math.ceil(1.5 * peak))
    if not options.slurm:
        if gpu > 1:
            raise ValueError("Direct multi-GPU runs require separate validation. Use a typed Slurm array")
        visible, memory = local_limits()
        if cpu > visible:
            raise ValueError(f"CPU budget exceeds the current limit of {visible}")
        if gpu and gpu > len(visible_devices()):
            raise ValueError("GPU budget exceeds visible devices")
        if memory is not None:
            slots = min(slots, int(memory * 0.85 // per_worker))
            if slots < 1:
                raise ValueError("Insufficient memory for one automatic worker")
        else:
            slots = 1
    rows = []
    for index, name in enumerate(spec["formulas"]):
        total = spec["num_structures"]
        if spec["mode"] == "replay":
            available = len(spec["libraries"][name])
            total = min(total or available, available)
        sample = options.recommendations.get(name, {})
        threads = sample.get("fastest" if total == 1 else "threads", 1)
        if threads not in (1, 2, 4) or threads > cpu:
            threads = 1
        rows.append(dict(formula=name, index=index, count=total, threads=threads, parts=1))
    # Spare slots go to the largest outstanding per-worker loads, in stable order.
    free = cpu - sum(max(row["threads"], options.min_cpus) for row in rows)
    heap = [(-row["count"], row["index"]) for row in rows if row["count"] > 1]
    heapq.heapify(heap)
    for _ in range(slots - len(rows)):
        while heap and max(rows[heap[0][1]]["threads"], options.min_cpus) > free:
            heapq.heappop(heap)
        if not heap:
            break
        _, i = heapq.heappop(heap)
        row = rows[i]
        row["parts"] += 1
        free -= max(row["threads"], options.min_cpus)
        if row["parts"] < row["count"]:
            heapq.heappush(heap, (-row["count"] / row["parts"], i))
    units = []
    for row in rows:
        for part, (start, end) in enumerate(split_attempts(row["count"], row["parts"])):
            units.append(dict(system=row["index"], part=part, start=start, end=end, threads=row["threads"]))

    def latency(unit):
        name = rows[unit["system"]]["formula"]
        result = options.recommendations.get(name, {})
        return unit["part"], result.get("seconds", math.inf), unit["system"]

    units.sort(key=latency)
    # Never trade a parallel slot for a latency hint. On Slurm only use CPUs
    # already paid for by this array element's memory reservation.
    for unit in units:
        name = rows[unit["system"]]["formula"]
        width = unit["threads"]
        peak_width = options.recommendations.get(name, {}).get("fastest", width)
        available = max(width, options.min_cpus) if options.slurm else width + max(0, free)
        if peak_width in (1, 2, 4) and peak_width != width and peak_width <= available:
            unit["startup_threads"] = peak_width
            if not options.slurm:
                free -= max(0, peak_width - width)
    widths = [max(unit["threads"], options.min_cpus) for unit in units]
    concurrency = _parallelism(widths, cpu, slots)
    return dict(
        version=VERSION,
        cpu_budget=cpu,
        gpu_budget=gpu,
        slurm=options.slurm,
        gpu_type=options.gpu_type,
        concurrent=concurrency,
        memory_per_worker=per_worker,
        min_cpus=options.min_cpus,
        systems=rows,
        units=units,
        calibration_id=options.calibration_id,
        calibration_cost=options.calibration_cost,
        recommendations=options.recommendations,
    )


def validate_plan(spec: dict) -> None:
    """Check a frozen plan offline, without replanning on the machine reading it."""
    plan = spec["optimization"]
    if not isinstance(plan, dict) or plan.get("version") != VERSION:
        raise ValueError("Unsupported automatic execution plan version")
    try:
        systems, units = plan["systems"], plan["units"]
        cpu, gpu, concurrent = plan["cpu_budget"], plan["gpu_budget"], plan["concurrent"]
        if (
            not isinstance(systems, list)
            or not isinstance(units, list)
            or len(systems) != len(spec["formulas"])
            or not all(type(n) is int for n in (cpu, gpu, concurrent))
            or not 0 <= gpu <= cpu <= 65536
            or not 1 <= concurrent <= min(len(units), gpu or cpu)
            or bool(gpu) != (spec["relaxation"]["device"] == "cuda")
        ):
            raise ValueError("Invalid automatic resource limits")
        expected = {}
        for index, row in enumerate(systems):
            name = spec["formulas"][index]
            count = spec["num_structures"]
            if spec["mode"] == "replay":
                available = len(spec["libraries"][name])
                count = min(count or available, available)
            if (
                row["formula"] != name
                or row["index"] != index
                or row["count"] != count
                or type(count) is not int
                or type(row["parts"]) is not int
                or not 1 <= row["parts"] <= min(count, cpu, len(units) - len(expected))
                or row["threads"] not in (1, 2, 4)
                or row["threads"] > cpu
            ):
                raise ValueError("Invalid automatic system or attempt count")
            for part, (start, end) in enumerate(split_attempts(count, row["parts"])):
                expected[(index, part)] = start, end, row["threads"]
        for unit in units:
            fields = ("system", "part", "start", "end", "threads")
            if any(type(unit[k]) is not int for k in fields):
                raise ValueError("Invalid automatic worker identity")
            key = unit["system"], unit["part"]
            startup = unit.get("startup_threads", unit["threads"])
            if (
                expected.pop(key, None) != (unit["start"], unit["end"], unit["threads"])
                or type(startup) is not int
                or startup not in (1, 2, 4)
                or startup > cpu
            ):
                raise ValueError("Invalid automatic worker interval or thread count")
        if expected:
            raise ValueError("Missing automatic worker interval")
    except (KeyError, IndexError, TypeError, AttributeError) as error:
        raise ValueError("Invalid automatic execution plan") from error


def units_for(spec: dict) -> list[dict]:
    """Map worker indices to systems without changing user-facing task identity."""
    from cryoxplorer.identity import execution_ids

    if "optimization" in spec:
        return spec["optimization"]["units"]
    return [{"system": i} for i in range(len(execution_ids(spec)))]


def unit_lock(root: Path, formula: str, unit: dict) -> Path:
    """Keep each shard's lifetime lock distinct from the progress lock."""
    tag = f"{formula}.part-{unit['part']}" if "part" in unit else formula
    return root / ".locks" / f"{tag}.lock"


def automatic_options(settings: dict, scheduler) -> Automatic:
    """Accept budgets and a trial identifier only. Measurements cannot be client-supplied."""
    from cryoxplorer.agent.resources import identifier

    if not isinstance(settings, dict) or set(settings) - {"cpu_budget", "gpu_budget", "calibration_id"}:
        raise ValueError("Invalid automatic optimization fields")
    calibration_id = settings.get("calibration_id", "")
    if calibration_id != "":
        identifier(calibration_id)
    number = settings.get("gpu_budget", 0)
    return Automatic(
        cpu_budget=settings.get("cpu_budget", 0),
        gpu_budget=number,
        slurm=scheduler is not None,
        gpu_type=gpu_type(scheduler.gres) if scheduler and number else "",
        calibration_id=calibration_id,
    )
