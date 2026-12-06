import ctypes
import errno
import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from cryoxplorer import ap
from cryoxplorer.workflow import run_formula


def test_default_jit_is_private_local_and_model_cache_stays_with_run(tmp_path):
    work = tmp_path / "Si/.work"
    environment = {}
    ap.prepare_symmetrix_cache(environment, work)
    jit = Path(environment["SYMMETRIX_JIT_CACHE"])
    assert jit.is_relative_to(Path("/tmp")) and not jit.is_relative_to(tmp_path)
    assert stat.S_IMODE(jit.stat().st_mode) == 0o700 and jit.stat().st_uid == os.getuid()
    assert environment["AIRSSPY_SYMMETRIX_CACHE"] == str(tmp_path / ".cache/models")
    assert not list(jit.glob(".publish-probe-*"))


def test_explicit_jit_cache_must_be_private_and_not_a_symlink(tmp_path):
    jit = tmp_path / "jit"
    jit.mkdir(mode=0o755)
    with pytest.raises(PermissionError, match="0700"):
        ap.prepare_symmetrix_cache({"SYMMETRIX_JIT_CACHE": str(jit)}, tmp_path / "Si/.work")
    link = tmp_path / "link"
    link.symlink_to(jit)
    with pytest.raises(PermissionError, match="symlink"):
        ap.prepare_symmetrix_cache({"SYMMETRIX_JIT_CACHE": str(link)}, tmp_path / "Si/.work")


def test_unsupported_filesystem_fails_before_starting_ap(make_run, fake_ap, tmp_path, monkeypatch):
    def unsupported(*args):
        assert args[-1] == 1  # RENAME_NOREPLACE is essential, plain rename is insufficient.
        ctypes.set_errno(errno.EOPNOTSUPP)
        return -1

    monkeypatch.setattr(ap.ctypes, "CDLL", lambda *args, **kwargs: SimpleNamespace(renameat2=unsupported))
    monkeypatch.setenv("SYMMETRIX_JIT_CACHE", str(tmp_path / "jit"))
    root = make_run(target=1)
    result = run_formula(root, "Si")
    assert result["status"] == "FAILED" and "atomic no-replace rename" in result["reason"]
    assert result["attempted"] == 0 and not fake_ap[1].exists()
    assert not list((tmp_path / "jit").glob(".publish-probe-*"))


def test_ap_log_records_requested_cpu_and_keeps_finalize_warning_nonfatal(make_run, fake_ap, monkeypatch):
    import json

    from cryoxplorer.records import formula_paths

    monkeypatch.setenv("SYMMETRIX_BACKEND", "cuda13-sm89")
    executable = fake_ap[0]
    warning = "Kokkos::Cuda ERROR: Failed to call Kokkos::Cuda::finalize()"
    executable.write_text(executable.read_text() + f"\nprint({warning!r}, flush=True)\n")
    root = make_run(target=None, max_attempts=1)
    result = run_formula(root, "Si")
    assert result["converged"] == 1 and result["status"] == "DONE"
    log = (formula_paths(root / "Si")[1] / "ap.log").read_text()
    start = next(json.loads(line) for line in log.splitlines() if line.startswith('{"event": "ap_start"'))
    assert start["environment"]["SYMMETRIX_BACKEND"] == "cpu"
    assert "Kokkos::Cuda ERROR" in log
    assert '"reason": "environment_error"' not in log
