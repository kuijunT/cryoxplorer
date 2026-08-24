from __future__ import annotations

import shlex
from pathlib import Path

from airss_benchmark.slurm.plan import load_plan


def write_job_scripts(plan_dir: Path) -> dict[str, Path]:
    """Write deterministic generation and relaxation array scripts."""
    plan_dir = plan_dir.expanduser().resolve()
    plan = load_plan(plan_dir)
    identity = plan["identity"]
    activation_script = identity.get("activation_script", str(Path.home() / ".mlp" / "bin" / "activate"))
    scripts_dir = plan_dir / "scripts"
    scripts_dir.mkdir(exist_ok=True)
    scripts = {"generation": scripts_dir / "generation.sbatch"}
    for backend in sorted(identity["relaxation_configs"]):
        scripts[f"relaxation:{backend}"] = scripts_dir / f"relaxation-{backend}.sbatch"
    for scope, path in scripts.items():
        phase, _, backend = scope.partition(":")
        content = _script_content(activation_script, phase, backend or None)
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            temporary = path.with_suffix(path.suffix + ".tmp")
            temporary.write_text(content, encoding="utf-8")
            temporary.chmod(0o755)
            temporary.replace(path)
    return scripts


def _script_content(activation_script: str, phase: str, backend: str | None) -> str:
    backend_argument = f" --backend {shlex.quote(backend)}" if backend else ""
    backend_text = f" backend={backend}" if backend else ""
    return (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "plan_dir=$1\n"
        f"source {shlex.quote(activation_script)}\n"
        f'echo "AIRSS task start: job=${{SLURM_JOB_ID:-unknown}} array=${{SLURM_ARRAY_TASK_ID:-unknown}} '
        f'host=$(hostname) phase={phase}{backend_text}"\n'
        f"worker_args=(--phase {phase}{backend_argument} --index \"${{SLURM_ARRAY_TASK_ID}}\")\n"
        "[[ \"${2:-}\" == retry ]] && worker_args+=(--retry-incomplete)\n"
        "python -m airss_benchmark.slurm.cli worker \"$plan_dir\" \"${worker_args[@]}\"\n"
    )
