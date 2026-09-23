"""Render deterministic sbatch scripts for generation and relaxation arrays."""

from __future__ import annotations

import shlex
from pathlib import Path

from airss_benchmark.slurm.plan import load_plan


def write_job_scripts(plan_dir: Path) -> dict[str, Path]:
    """Write deterministic generation and relaxation array scripts."""
    plan_dir = plan_dir.expanduser().resolve()
    plan = load_plan(plan_dir)
    identity = plan["identity"]
    activation_script = identity.get("activation_script", "/home/taokuijun/.Structure-search/bin/activate")
    scripts_dir = plan_dir / "scripts"
    scripts_dir.mkdir(exist_ok=True)
    scripts = {"generation": scripts_dir / "generation.sbatch"}
    for backend in sorted(identity["relaxation_configs"]):
        scripts[f"relaxation:{backend}"] = scripts_dir / f"relaxation-{backend}.sbatch"
    for scope, path in scripts.items():
        phase, _, backend = scope.partition(":")
        config = identity["relaxation_configs"].get(backend, {})
        content = _script_content(activation_script, phase, backend or None, config.get("omp_num_threads"))
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            temporary = path.with_suffix(path.suffix + ".tmp")
            temporary.write_text(content, encoding="utf-8")
            temporary.chmod(0o755)
            temporary.replace(path)
    return scripts


def _script_content(activation_script: str, phase: str, backend: str | None, omp_num_threads: int | None) -> str:
    backend_argument = f" --backend {shlex.quote(backend)}" if backend else ""
    backend_text = f" backend={backend}" if backend else ""
    signal_directive = "#SBATCH --signal=B:TERM@60\n" if phase == "relaxation" else ""
    return (
        "#!/usr/bin/env bash\n"
        f"{signal_directive}"
        "set -euo pipefail\n"
        "plan_dir=$1\n"
        f"source {shlex.quote(activation_script)}\n"
        f'airss_cpus="{omp_num_threads or "${SLURM_CPUS_PER_TASK:-1}"}"\n'
        'export OMP_NUM_THREADS="$airss_cpus"\n'
        "export MKL_NUM_THREADS=1\n"
        "export OPENBLAS_NUM_THREADS=1\n"
        "export NUMEXPR_NUM_THREADS=1\n"
        f'echo "AIRSS task start: job=${{SLURM_JOB_ID:-unknown}} array=${{SLURM_ARRAY_TASK_ID:-unknown}} '
        f'host=$(hostname) phase={phase}{backend_text}"\n'
        'echo "AIRSS CPU limits: cpus_per_task=${SLURM_CPUS_PER_TASK:-unset} '
        'omp=$OMP_NUM_THREADS mkl=$MKL_NUM_THREADS openblas=$OPENBLAS_NUM_THREADS numexpr=$NUMEXPR_NUM_THREADS"\n'
        'grep "^Cpus_allowed_list:" /proc/self/status || true\n'
        "task_offset=${2:-0}\n"
        "task_index=$((SLURM_ARRAY_TASK_ID + task_offset))\n"
        f"worker_args=(--phase {phase}{backend_argument} --index \"$task_index\")\n"
        "[[ \"${3:-}\" == retry ]] && worker_args+=(--retry-incomplete)\n"
        "exec python -m airss_benchmark.slurm.cli worker \"$plan_dir\" \"${worker_args[@]}\"\n"
    )
