from __future__ import annotations

import csv
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path


@dataclass(frozen=True)
class GenerationResult:
    formula: str
    success: bool
    generation_dir: Path
    generated_count: int
    error: str = ""


def read_formulas(csv_path: Path) -> list[str]:
    """Read unique, non-empty formulas from a CSV while preserving order."""
    csv_path = csv_path.resolve()
    if not csv_path.is_file():
        raise FileNotFoundError(f"CSV 文件不存在：{csv_path}")

    with csv_path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if "formula" not in (reader.fieldnames or []):
            raise ValueError(f"CSV 缺少 formula 列：{csv_path}")
        formulas = []
        seen = set()
        for row in reader:
            formula = (row.get("formula") or "").strip()
            if formula and formula not in seen:
                seen.add(formula)
                formulas.append(formula)
    return formulas


def prepare_formula_directory(formula: str, ref_seed_path: Path, output_dir: Path) -> tuple[Path, Path]:
    """Create a formula workspace and copy the reference seed into it."""
    _validate_formula_path(formula)
    ref_seed_path = ref_seed_path.resolve()
    if not ref_seed_path.is_file():
        raise FileNotFoundError(f"参考 seed 文件不存在：{ref_seed_path}")

    formula_dir = output_dir.resolve() / formula
    generation_dir = formula_dir / "generation"
    generation_dir.mkdir(parents=True, exist_ok=True)
    (formula_dir / "generation-orig").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ref_seed_path, formula_dir / f"{formula}.cell")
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
        "--formula",
        formula,
        "--build-only",
        "--nmax",
        str(n_structures),
        "--workdir",
        str(generation_dir),
    ]
    result = subprocess.run(
        command, cwd=formula_dir, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False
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
        return GenerationResult(formula, False, generation_dir, generated_count, error)
    return GenerationResult(formula, True, generation_dir, generated_count)


def generate_from_csv(
    csv_path: Path,
    ref_seed_path: Path,
    output_dir: Path,
    n_structures: int,
    ap_executable: str = "ap",
    max_workers: int = 1,
) -> list[GenerationResult]:
    """Generate AIRSS structures for every unique formula in a CSV."""
    if n_structures < 1:
        raise ValueError("n_structures 必须大于 0。")
    if max_workers < 1:
        raise ValueError("max_workers 必须大于 0。")
    ref_seed_path = ref_seed_path.resolve()
    if not ref_seed_path.is_file():
        raise FileNotFoundError(f"参考 seed 文件不存在：{ref_seed_path}")

    formulas = read_formulas(csv_path)
    generate = partial(
        _generate_formula_safely,
        ref_seed_path=ref_seed_path,
        output_dir=output_dir,
        n_structures=n_structures,
        ap_executable=ap_executable,
    )
    if max_workers == 1 or len(formulas) < 2:
        results = [generate(formula) for formula in formulas]
    else:
        with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="airss-generate") as executor:
            results = list(executor.map(generate, formulas))

    for result in results:
        formula = result.formula
        if result.success:
            print(f"{formula}：生成 {result.generated_count} 个结构 → {result.generation_dir}")
        else:
            print(f"{formula}：生成失败：{result.error}")
    return results


def _generate_formula_safely(
    formula: str, ref_seed_path: Path, output_dir: Path, n_structures: int, ap_executable: str
) -> GenerationResult:
    try:
        return generate_formula(formula, ref_seed_path, output_dir, n_structures, ap_executable)
    except Exception as error:
        generation_dir = output_dir.resolve() / formula / "generation"
        return GenerationResult(formula, False, generation_dir, 0, str(error))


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
    prefix = f"{formula}-"
    return sorted(
        path
        for path in generation_dir.glob("*.cell")
        if path.name.startswith(prefix) and not path.name.endswith("-orig.cell")
    )


def _validate_formula_path(formula: str) -> None:
    if not formula or formula in {".", ".."} or "/" in formula or "\\" in formula or "\0" in formula:
        raise ValueError(f"formula 不能用作目录名：{formula!r}")
