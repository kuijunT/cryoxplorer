"""Submit formula workers or bounded arrays of frozen automatic search shards."""

import json
import math
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from matcsg.identity import identity_field
from matcsg.locking import file_lock
from matcsg.optimization.planning import gpu_type
from matcsg.records import attempt_limit, progress, read_run, write_json
from matcsg.relaxation.config import RelaxationConfig
from matcsg.slurm.scheduler import _format_array_indices, _run, submit_job
from matcsg.slurm.status import status
from matcsg.store import atomic_bytes, candidate_records


@dataclass(frozen=True)
class SlurmOptions:
    partition: str | None = None
    account: str | None = None
    time_limit: str | None = None
    memory: str | None = None
    cpus_per_task: int | None = None
    gres: str | None = None
    exclude: str | None = None
    activation_script: str | None = None
    array_batch_size: int = 1001
    max_retries: int = 2
    sbatch: str = "sbatch"
    squeue: str = "squeue"
    sacct: str = "sacct"

    def __post_init__(self):
        if self.array_batch_size < 1 or self.max_retries < 0:
            raise ValueError("Invalid array size or retry limit")
        if self.cpus_per_task is not None and self.cpus_per_task < 1:
            raise ValueError("cpus-per-task must be positive")
        if self.activation_script is not None and not Path(self.activation_script).expanduser().is_file():
            raise FileNotFoundError(self.activation_script)


def memory_bytes(memory: str) -> int:
    """Parse a per-job memory limit. Slurm's default unit is MiB."""
    match = re.fullmatch(r"(\d+)([KMGT]?)", memory.upper())
    if not match:
        raise ValueError("Expected a Slurm memory size such as 4G")
    return int(match[1]) * 1024 ** (" KMGT".index(match[2] or "M"))


def allocation_floor(options: SlurmOptions, minimum: int) -> int:
    """Account for Slurm inflating CPU allocations to satisfy MaxMemPerCPU (MiB)."""
    requested = memory_bytes(options.memory) if options.memory else minimum
    if requested < minimum:
        raise ValueError("Insufficient Slurm memory per task for the measured peak")
    if not shutil.which("scontrol"):
        return 1
    try:
        output = _run(["scontrol", "-o", "show", "partition"]).stdout
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        # Workers also check actual allocations on sites without scontrol access.
        return 1
    widths = [1]
    for line in output.splitlines():
        row = dict(field.split("=", 1) for field in line.split() if "=" in field)
        if options.partition:
            if row.get("PartitionName") not in options.partition.split(","):
                continue
        elif row.get("Default") != "YES":
            continue
        limit = row.get("MaxMemPerCPU", "")
        if limit.isdecimal() and int(limit):
            widths.append(math.ceil(requested / (int(limit) * 1024**2)))
    return max(widths)


def validate_allocation(plan, options):
    """Check the frozen resource ceilings even when resuming with new scheduler options."""
    if not plan["slurm"]:
        raise ValueError("A local automatic run cannot be submitted to Slurm")
    if plan["gpu_budget"]:
        if gpu_type(options.gres) != plan["gpu_type"]:
            raise ValueError("Cannot change GPU type on resume")
    elif options.gres:
        raise ValueError("CPU optimization cannot request GPUs")
    if options.cpus_per_task is not None:
        raise ValueError("Automatic mode selects --cpus-per-task")
    if allocation_floor(options, plan["memory_per_worker"]) > plan["min_cpus"]:
        raise ValueError("Slurm allocation changed. Check memory per task and CPU budget")


def _groups(eligible, size, plan, cpus, workers):
    """Serialize arrays with distinct CPU requests to respect global caps."""
    groups = {}
    for index in eligible:
        offset = index // size * size
        width = max(plan["min_cpus"], plan["units"][index]["threads"]) if plan else cpus
        groups.setdefault((offset, width), []).append(index)
    for (offset, width), indices in groups.items():
        limit = min(plan["concurrent"], plan["cpu_budget"] // width, len(indices)) if plan else workers
        yield offset, indices, width, limit


def submit(root: Path, workers: int = 1, options: SlurmOptions = SlurmOptions(), *, dry_run=False) -> list[list[str]]:
    if workers < 1 or options.array_batch_size < 1 or options.max_retries < 0:
        raise ValueError("Invalid concurrency, array size or retry limit")
    record = read_run(root)
    if record.get("imported"):
        raise ValueError("Imported runs are read-only")
    plan = record["spec"].get("optimization")
    if plan:
        validate_allocation(plan, options)
    label = identity_field(record["spec"])
    RelaxationConfig(**record["spec"]["relaxation"])  # Validate the frozen relaxation settings.
    from matcsg.generation.runtime import resource_requirements

    resources = resource_requirements(record["spec"])
    budget = resources["threads"]
    cpus = options.cpus_per_task or budget
    if cpus < budget:
        raise ValueError("Slurm CPU allocation is smaller than the thread budget")
    if resources["uses_cuda"] and not re.search(r"(?:^|,)gpu(?::[^,:]+)?:[1-9][0-9]*(?:,|$)", options.gres or ""):
        raise ValueError("CUDA tasks require an explicit Slurm GPU resource request")
    activation = Path(options.activation_script).expanduser().resolve() if options.activation_script else None
    if activation is not None and not activation.is_file():
        raise FileNotFoundError(activation)
    root = root.resolve()
    with file_lock(root / ".locks/submission.lock", blocking=False):
        observed = status(root, squeue=options.squeue, sacct=options.sacct, per_unit=True)
        if any(row["status"] in {"PENDING", "RUNNING", "UNKNOWN"} and row.get("job_id") for row in observed["tasks"]):
            raise RuntimeError("Run has active or unknown scheduler jobs; refusing duplicate submission")
        if any(row["status"] == "RUNNING" for row in observed["tasks"]):
            raise RuntimeError("A local worker is already running")
        prior = sorted(
            (json.loads(p.read_text()) for p in (root / "submissions").glob("*.json")),
            key=lambda item: item["sequence"],
        )
        eligible = []
        verified = {}
        for row in observed["tasks"]:
            if plan and row["status"] == "DONE":
                key = row[label]
                if key not in verified:
                    verified[key] = {r["attempt"] for r in candidate_records(root / key)}
                unit = plan["units"][row["index"]]
                if all(i in verified[key] for i in range(unit["start"], unit["end"] + 1)):
                    continue
            elif row["status"] == "DONE":
                actual = progress(root / row[label])
                spec = record["spec"]
                target = spec.get("target_successes")  # Only existing frozen runs have success targets.
                if target is not None and actual["converged"] >= target:
                    continue
                limit = attempt_limit(spec)
                if target is None:
                    if spec["mode"] == "replay":
                        available = len(spec["libraries"][row[label]])
                    elif spec.get("generation_kind") == "candidates":
                        from matcsg.generation.frozen import read_prepared

                        frozen = root / row[label] / ".prepared"
                        available = len(read_prepared(frozen, record, row[label])[0]) if frozen.exists() else None
                    else:
                        available = None
                    if available is not None:
                        limit = available if limit is None else min(limit, available)
                    if limit is not None and actual["attempted"] >= limit:
                        continue
            retries = sum(row["index"] in submission["indices"] for submission in prior)
            if retries > options.max_retries:
                raise RuntimeError(f"Retry limit reached for {row[label]}")
            eligible.append(row["index"])
        if not eligible:
            return []
        script = root / "worker.sbatch"
        source = f"source {shlex.quote(str(activation))}\n" if activation is not None else ""
        text = (
            "#!/usr/bin/env bash\n#SBATCH --signal=B:TERM@60\nset -euo pipefail\n"
            + source
            + f'exec {shlex.quote(sys.executable)} -m matcsg.worker "$1" '
            '--index "$((SLURM_ARRAY_TASK_ID + $2))"\n'
        )
        commands, dependency = [], None
        for offset, indices, width, limit in _groups(eligible, options.array_batch_size, plan, cpus, workers):
            command = [
                options.sbatch,
                "--parsable",
                f"--array={_format_array_indices(i - offset for i in indices)}%{limit}",
                f"--job-name=matcsg-{record['run_id'][:8]}",
                f"--output={root / 'slurm-%A_%a.log'}",
                f"--cpus-per-task={width}",
            ]
            for key, value in {
                "partition": options.partition,
                "account": options.account,
                "time": options.time_limit,
                "mem": options.memory or (f"{-(-plan['memory_per_worker'] // (1 << 20))}M" if plan else None),
                "gres": options.gres,
                "exclude": options.exclude,
            }.items():
                if value is not None:
                    command.append(f"--{key}={value}")
            if dependency is not None:
                command.append(f"--dependency=afterany:{dependency}")
            command.extend([str(script), str(root), str(offset)])
            commands.append(command)
            if dry_run:
                print(shlex.join(command))
                dependency = "PREVIOUS_JOB"
            else:
                atomic_bytes(script, text.encode())
                script.chmod(0o755)
                job_id = submit_job(command)
                write_json(
                    root / "submissions" / f"{uuid4().hex}.json",
                    {
                        "job_id": job_id,
                        "indices": indices,
                        "offset": offset,
                        "sequence": len(prior),
                        "command": command,
                    },
                )
                prior.append({"indices": indices})
                dependency = job_id
        return commands
