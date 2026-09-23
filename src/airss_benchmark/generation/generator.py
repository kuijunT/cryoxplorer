"""Generate and organize immutable candidate libraries for one chemical formula."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GenerationResult:
    formula: str
    success: bool
    generation_dir: Path
    generated_count: int
    error: str = ""


def prepare_formula_directory(formula: str, ref_seed_path: Path, output_dir: Path) -> tuple[Path, Path]:
    """Create a formula workspace and inject a buildcell-compatible formula directive."""
    _validate_formula_path(formula)
    ref_seed_path = ref_seed_path.resolve()
    if not ref_seed_path.is_file():
        raise FileNotFoundError(f"参考 seed 文件不存在：{ref_seed_path}")

    formula_dir = output_dir.resolve() / formula
    generation_dir = formula_dir / "generation"
    generation_dir.mkdir(parents=True, exist_ok=True)
    (formula_dir / "generation-orig").mkdir(parents=True, exist_ok=True)
    seed_lines = [
        line for line in ref_seed_path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().upper().startswith("#FORMULA=")
    ]
    (formula_dir / f"{formula}.cell").write_text(f"#FORMULA={formula}\n" + "\n".join(seed_lines) + "\n", encoding="utf-8")
    return formula_dir, generation_dir


def generate_formula(
    formula: str,
    ref_seed_path: Path,
    output_dir: Path,
    n_structures: int,
    ap_executable: str = "ap",
) -> GenerationResult:
    """Generate AIRSS structures for one formula with ap --build-only."""
    if n_structures < 1:
        raise ValueError("n_structures 必须大于 0。")

    formula_dir, generation_dir = prepare_formula_directory(formula, ref_seed_path, output_dir)
    executable = shutil.which(ap_executable)
    if executable is None:
        return GenerationResult(formula, False, generation_dir, 0, f"找不到 ap 命令：{ap_executable}")

    before = set(_generated_structures(generation_dir, formula))
    command = [
        executable,
        "run",
        "search",
        "--seed",
        formula,
        "--build-only",
        "--walltime-buffer",
        "0",
        "--nmax",
        str(n_structures),
        "--workdir",
        str(generation_dir),
    ]
    result = subprocess.run(
        command, cwd=formula_dir, env=_generation_environment(), text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, check=False
    )
    (generation_dir / f"{formula}.cell").unlink(missing_ok=True)
    save_original_cells(generation_dir, formula_dir / "generation-orig")
    after = set(_generated_structures(generation_dir, formula))
    generated_count = len(after - before)
    if result.returncode:
        error = (result.stdout or "").strip() or f"ap 执行失败，退出码：{result.returncode}"
        return GenerationResult(formula, False, generation_dir, generated_count, error)
    if generated_count < n_structures:
        error = f"计划生成 {n_structures} 个结构，实际生成 {generated_count} 个。"
        output = (result.stdout or "").strip()
        if output:
            error = f"{error} AP 输出：{output}"
        return GenerationResult(formula, False, generation_dir, generated_count, error)
    return GenerationResult(formula, True, generation_dir, generated_count)


def save_original_cells(generation_dir: Path, original_dir: Path) -> list[Path]:
    """Move generated ``*-orig.cell`` files into the formula's original-structure directory."""
    original_dir.mkdir(parents=True, exist_ok=True)
    saved = []
    for source in sorted(generation_dir.glob("*-orig.cell")):
        destination = original_dir / source.name
        if destination.exists():
            if source.read_bytes() != destination.read_bytes():
                raise FileExistsError(f"原始结构目标已存在且内容不同：{destination}")
            source.unlink()
        else:
            shutil.move(str(source), destination)
        saved.append(destination)
    return saved


def _generated_structures(generation_dir: Path, formula: str) -> list[Path]:
    """Return generated candidates while excluding AIRSS original-cell snapshots."""
    prefix = f"{formula}-"
    return sorted(
        path
        for path in generation_dir.glob("*.cell")
        if path.name.startswith(prefix) and not path.name.endswith("-orig.cell") and path.stat().st_size > 0
    )


def _validate_formula_path(formula: str) -> None:
    if not formula or formula in {".", ".."} or "/" in formula or "\\" in formula or "\0" in formula:
        raise ValueError(f"formula 不能用作目录名：{formula!r}")


def _generation_environment() -> dict[str, str]:
    """Give each Slurm array element a distinct AIRSS working identity."""
    environment = os.environ.copy()
    array_job_id = environment.get("SLURM_ARRAY_JOB_ID")
    array_task_id = environment.get("SLURM_ARRAY_TASK_ID")
    if array_job_id and array_task_id is not None:
        environment["SLURM_JOB_ID"] = f"{array_job_id}_{array_task_id}"
    return environment
