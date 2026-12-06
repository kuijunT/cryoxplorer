"""Submit only formula workers; no generation/relaxation phases or plan schemas."""

import json
import re
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from cryoxplorer.identity import identity_field
from cryoxplorer.locking import file_lock
from cryoxplorer.records import progress, read_run, structure_limit, write_json
from cryoxplorer.relaxation.config import RelaxationConfig
from cryoxplorer.slurm.scheduler import _format_array_indices, submit_job
from cryoxplorer.slurm.status import status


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


def submit(root: Path, workers: int = 1, options: SlurmOptions = SlurmOptions(), *, dry_run=False) -> list[list[str]]:
    if workers < 1 or options.array_batch_size < 1 or options.max_retries < 0:
        raise ValueError("Invalid concurrency, array size or retry limit")
    record = read_run(root)
    label = identity_field(record["spec"])
    RelaxationConfig(**record["spec"]["relaxation"])  # Validate the frozen relaxation settings.
    from cryoxplorer.generation.runtime import resource_requirements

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
        observed = status(root, squeue=options.squeue, sacct=options.sacct)
        if any(row["status"] in {"PENDING", "RUNNING", "UNKNOWN"} and row.get("job_id") for row in observed["tasks"]):
            raise RuntimeError("Run has active or unknown scheduler jobs; refusing duplicate submission")
        if any(row["status"] == "RUNNING" for row in observed["tasks"]):
            raise RuntimeError("A local worker is already running")
        prior = sorted(
            (json.loads(p.read_text()) for p in (root / "submissions").glob("*.json")),
            key=lambda item: item["sequence"],
        )
        eligible = []
        for row in observed["tasks"]:
            if row["status"] == "DONE":
                actual = progress(root / row[label])
                spec = record["spec"]
                target = spec.get("target_successes")  # Only existing frozen runs have success targets.
                if target is not None and actual["converged"] >= target:
                    continue
                limit = structure_limit(spec)
                if target is None:
                    if spec["mode"] == "replay":
                        available = len(spec["libraries"][row[label]])
                    elif spec.get("generation_kind") == "candidates":
                        from cryoxplorer.generation.frozen import read_prepared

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
            + f'exec {shlex.quote(sys.executable)} -m cryoxplorer.worker "$1" '
            '--index "$((SLURM_ARRAY_TASK_ID + $2))"\n'
        )
        commands, dependency = [], None
        for offset in sorted({index // options.array_batch_size * options.array_batch_size for index in eligible}):
            indices = [index for index in eligible if offset <= index < offset + options.array_batch_size]
            command = [
                options.sbatch,
                "--parsable",
                f"--array={_format_array_indices(i - offset for i in indices)}%{workers}",
                f"--job-name=cryox-{record['run_id'][:8]}",
                f"--output={root / 'slurm-%A_%a.log'}",
                f"--cpus-per-task={cpus}",
            ]
            for key, value in {
                "partition": options.partition,
                "account": options.account,
                "time": options.time_limit,
                "mem": options.memory,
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
                script.write_text(text)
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
