"""Print a read-only inventory of local reports and possible Git artifacts."""

import os
import subprocess
from collections import Counter
from pathlib import Path
from zipfile import BadZipFile, ZipFile

BYTE_LIMIT = 1_000_000
LINE_LIMIT = 10_000
DATA_SUFFIXES = {".cell", ".cif", ".csv", ".extxyz", ".npy", ".npz", ".res", ".traj", ".xyz"}
LOG_SUFFIXES = {".log", ".out", ".err", ".stdout", ".stderr"}
TEST_DIRS = {"test-results", "playwright-report", "htmlcov"}
TEMP_DIRS = {
    ".cache",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".local-build",
}


def _test_output(path: Path) -> bool:
    """Recognize common runner and coverage artifacts by name."""
    name = path.name.lower()
    return (
        bool(TEST_DIRS.intersection(path.parts[:-1]))
        or name == ".coverage"
        or name.startswith(".coverage.")
        or (name.endswith(".xml") and name.startswith(("coverage", "pytest", "junit", "test-results")))
    )


def _category(path: Path, header: bytes) -> str:
    """Classify report artifacts by format, keeping scientific traces distinct."""
    suffix = path.suffix.lower()
    if suffix in DATA_SUFFIXES or path.name in {"stages.jsonl", "endpoints.jsonl"}:
        return "科研数据"
    if suffix in LOG_SUFFIXES or suffix == ".jsonl":
        return "日志"
    if (suffix == ".xml" and b"<testsuite" in header) or _test_output(path):
        return "测试输出"
    return "其他"


def _inspect(root: Path, path: Path) -> tuple[str, int | None]:
    """Count lines in bounded memory, including the last unterminated line."""
    with (root / path).open("rb") as stream:
        first = stream.read(8192)
        category = _category(path, first)
        if b"\0" in first:
            return category, None
        lines = first.count(b"\n")
        last = first[-1:]
        while chunk := stream.read(1024 * 1024):
            lines += chunk.count(b"\n")
            last = chunk[-1:]
        return category, lines + int(bool(last) and last != b"\n")


def _archive_totals(path: Path) -> tuple[int, int]:
    """Read ZIP directory entries only. Exclude the archive's own manifest."""
    with ZipFile(path) as archive:
        files = [item for item in archive.infolist() if not item.is_dir() and item.filename != "manifest.json"]
        return len(files), sum(item.file_size for item in files)


def _warn(error: OSError) -> None:
    print(f"无法读取，统计可能不完整  {error}")


def check_reports(root: Path) -> None:
    """Summarize the reports directory without following symlinks or extracting files."""
    reports = root / "reports"
    counts: Counter[str] = Counter()
    total_bytes = archived = original_bytes = zip_bytes = 0
    texts: list[tuple[int, str, int]] = []
    large = []
    if reports.is_symlink():
        print("已跳过符号链接 reports/")
        return
    paths = reports.walk(on_error=_warn) if reports.is_dir() else ()
    for folder, _, names in paths:
        for name in names:
            path = folder / name
            relative = path.relative_to(root)
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                size = path.stat().st_size
                total_bytes += size
                if path.suffix.lower() == ".zip" and reports / "archive" in path.parents:
                    counts["归档包"] += 1
                    zip_bytes += size
                    members, raw_bytes = _archive_totals(path)
                    archived += members
                    original_bytes += raw_bytes
                    continue
                category, lines = _inspect(root, relative)
                counts[category] += 1
                if lines is not None:
                    texts.append((size, relative.as_posix(), lines))
                if category in {"日志", "测试输出"} and (size > BYTE_LIMIT or (lines or 0) > LINE_LIMIT):
                    large.append((relative, size, lines))
            except BadZipFile:
                print(f"归档损坏，未计入包内文件  {relative}")
            except OSError as exc:
                _warn(exc)

    print(f"reports/  {counts.total()} 个文件，{total_bytes:,} B，文本 {sum(t[2] for t in texts):,} 行")
    print(
        "按格式估算  " + "  ".join(f"{key} {counts[key]}" for key in ("日志", "测试输出", "科研数据", "归档包", "其他"))
    )
    print(f"已归档 {archived} 个文件，原始 {original_bytes:,} B，ZIP {zip_bytes:,} B")
    print("最大的 10 个文本文件")
    for size, relative, lines in sorted(texts, key=lambda item: (-item[0], item[1]))[:10]:
        print(f"  {size:>12,} B  {lines:>9,} 行  {relative}")
    print(f"大日志和测试输出（超过 1 MB 或 10,000 行）共 {len(large)} 项")
    for relative, size, lines in sorted(large):
        detail = f"{lines:,} 行" if lines is not None else "二进制"
        print(f"  {relative}  {size:,} B  {detail}")


def _suspicious(path: Path) -> bool:
    """Flag generated filenames in Git without opening working-tree files."""
    return (
        path.parts[0] == "reports"
        or bool(TEMP_DIRS.intersection(path.parts[:-1]))
        or path.suffix.lower() in LOG_SUFFIXES | {".pyc", ".pyo", ".jsonl", ".tsbuildinfo"}
        or _test_output(path)
    )


def check_git(root: Path) -> None:
    """List staged and untracked artifacts, respecting Git ignores and avoiding index refresh."""
    command = [
        "git",
        "--no-optional-locks",
        "status",
        "--porcelain=v1",
        "-z",
        "--no-renames",
        "--untracked-files=all",
        "--ignore-submodules=all",
    ]
    try:
        data = subprocess.run(command, cwd=root, check=True, capture_output=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"无法检查 Git 变更  {exc}")
        return
    print("Git 中疑似开发产物（仅提示）")
    found = False
    for entry in data.split(b"\0"):
        if not entry:
            continue
        status, path = entry[:2], Path(os.fsdecode(entry[3:]))
        if (status == b"??" or status[:1] in {b"A", b"M", b"T"}) and _suspicious(path):
            label = "未跟踪" if status == b"??" else "已暂存"
            print(f"  {label}  {path.as_posix()}")
            found = True
    if not found:
        print("  未发现")


if __name__ == "__main__":
    project = Path(__file__).resolve().parents[1]
    check_reports(project)
    check_git(project)
