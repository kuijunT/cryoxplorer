"""AIRSS-specific seed preparation for the public AP search command."""

from pathlib import Path


def prepare_seed(formula: str, template: bytes, workdir: Path) -> Path:
    lines = [line for line in template.decode().splitlines() if not line.lstrip().upper().startswith("#FORMULA=")]
    path = workdir / f"{formula}.cell"
    path.write_text(f"#FORMULA={formula}\n" + "\n".join(lines) + "\n")
    return path
