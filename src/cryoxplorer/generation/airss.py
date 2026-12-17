"""AIRSS-specific seed preparation for the public AP search command."""

from pathlib import Path


def render_seed(formula: str, template: bytes) -> str:
    """Inject the normalized formula identically for previews and published seeds."""
    lines = [line for line in template.decode().splitlines() if not line.lstrip().upper().startswith("#FORMULA=")]
    return f"#FORMULA={formula}\n" + "\n".join(lines) + "\n"


def prepare_seed(formula: str, template: bytes, workdir: Path) -> Path:
    path = workdir / f"{formula}.cell"
    path.write_text(render_seed(formula, template))
    return path


def normalize_config(data, path, runtime_options):
    if runtime_options:
        raise ValueError(f"Unsupported AIRSS runtime options: {sorted(runtime_options)}")
    if set(data) - {"seed_cell"}:
        raise ValueError(f"Unsupported airss settings: {sorted(set(data) - {'seed_cell'})}")
    value = data.get("seed_cell", "ref_seed.cell")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("AIRSS seed_cell must be a nonempty path")
    seed = Path(value).expanduser()
    # Empty/missing AIRSS config preserves its original working-directory fallback.
    if not seed.is_absolute() and "seed_cell" in data:
        seed = path.parent / seed
    return {"seed_cell": str(seed.resolve())}


def resource_files(config):
    # Workflow freezes the selected seed bytes separately, including --seed-cell overrides.
    return []


def prepare(formula, template, workdir, config, num_structures=None):
    return {"kind": "seed", "seed": prepare_seed(formula, template, workdir)}
