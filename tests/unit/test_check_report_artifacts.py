"""Read-only report inventory and Git checks in disposable repositories."""

import subprocess
from pathlib import Path
from zipfile import ZipFile

import pytest
from scripts import check_report_artifacts as audit


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def test_missing_and_empty_reports(tmp_path, capsys):
    audit.check_reports(tmp_path)
    assert "0 个文件" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())
    (tmp_path / "reports").mkdir()
    audit.check_reports(tmp_path)
    assert "0 个文件" in capsys.readouterr().out
    assert not list((tmp_path / "reports").iterdir())


def test_inventory_thresholds_and_archive(tmp_path, capsys):
    root = tmp_path / "reports"
    archive = root / "archive"
    archive.mkdir(parents=True)
    (root / "短行.log").write_bytes(b"x\n" * 10_000 + b"x")
    (root / "long.log").write_bytes(b"x" * 1_000_001)
    (root / "limit.log").write_bytes(b"x" * 1_000_000)
    (root / "boundary.log").write_bytes(b"x\n" * 10_000)
    (root / "tests.xml").write_text("<testsuites/>")
    (root / "sample.cell").write_text("Si")
    (root / "stages.jsonl").write_bytes(b"{}\n" * 10_001)
    (root / "binary.bin").write_bytes(b"\0" * 1_100_000)
    with ZipFile(archive / "old.zip", "w") as compressed:
        compressed.writestr("manifest.json", "{}")
        compressed.writestr("reports/old.log", "abc")
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    audit.check_reports(tmp_path)
    output = capsys.readouterr().out
    assert "9 个文件" in output and "日志 4" in output and "测试输出 1" in output and "科研数据 2" in output
    assert "已归档 1 个文件" in output and "3 B" in output
    assert "binary.bin" not in output
    warnings = output.split("大日志")[1]
    assert "短行.log" in warnings and "long.log" in warnings
    assert "limit.log" not in warnings and "boundary.log" not in warnings and "stages.jsonl" not in warnings
    assert before == {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_largest_ten_and_invalid_zip(tmp_path, capsys):
    root = tmp_path / "reports"
    (root / "archive").mkdir(parents=True)
    (root / "archive/broken.zip").write_bytes(b"PK\x03\x04")
    for i in range(12):
        (root / f"file-{i}.md").write_bytes(b"x" * (i + 1))
    audit.check_reports(tmp_path)
    output = capsys.readouterr().out
    assert "broken.zip" in output
    assert output.count(".md") == 10
    assert output.index("file-11.md") < output.index("file-2.md")


def test_large_test_outputs_and_binary_files(tmp_path, capsys):
    results = tmp_path / "reports/test-results"
    results.mkdir(parents=True)
    (results / "suite.xml").write_bytes(b"<testsuite>" + b"\n" * 10_001 + b"</testsuite>")
    (results / "trace.zip").write_bytes(b"\0" * 1_000_001)
    audit.check_reports(tmp_path)
    warnings = capsys.readouterr().out.split("大日志")[1]
    assert "suite.xml" in warnings and "10,002 行" in warnings
    assert "trace.zip" in warnings and "二进制" in warnings


def test_symlinks_are_not_followed(tmp_path, capsys):
    outside = tmp_path / "unrelated"
    outside.mkdir()
    target = outside / "outside.log"
    target.write_text("private")
    root = tmp_path / "reports"
    try:
        root.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Symlinks unavailable: {exc}")
    audit.check_reports(tmp_path)
    assert "outside.log" not in capsys.readouterr().out
    root.unlink()
    root.mkdir()
    (root / "sub").symlink_to(outside, target_is_directory=True)
    (root / "alias.log").symlink_to(target)
    audit.check_reports(tmp_path)
    assert "0 个文件" in capsys.readouterr().out


def test_git_status_distinguishes_ignored_staged_and_untracked(tmp_path, capsys):
    _git(tmp_path, "init", "-q")
    (tmp_path / ".gitignore").write_text("reports/\n*.pyc\n")
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports/ignored.log").touch()
    (tmp_path / "reports/forced.log").touch()
    (tmp_path / "项目 test.log").touch()
    (tmp_path / "cache.pyc").touch()
    (tmp_path / "junit.xml").touch()
    (tmp_path / ".coveragerc").touch()
    (tmp_path / "test-results").mkdir()
    (tmp_path / "test-results/trace.zip").touch()
    (tmp_path / "example.py").touch()
    _git(tmp_path, "add", "-f", "reports/forced.log", "项目 test.log", "cache.pyc", "example.py")
    index = tmp_path / ".git/index"
    original = index.read_bytes(), index.stat().st_mtime_ns
    audit.check_git(tmp_path)
    output = capsys.readouterr().out
    assert "已暂存  项目 test.log" in output and "已暂存  reports/forced.log" in output
    assert "已暂存  cache.pyc" in output and "未跟踪  junit.xml" in output
    assert "未跟踪  test-results/trace.zip" in output
    assert "ignored.log" not in output and "example.py" not in output and ".coveragerc" not in output
    assert (index.read_bytes(), index.stat().st_mtime_ns) == original


def test_git_unavailable(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    audit.check_git(tmp_path)
    assert "无法检查" in capsys.readouterr().out
