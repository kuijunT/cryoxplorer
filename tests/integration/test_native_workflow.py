"""Explicit opt-in AP/buildcell/Symmetrix check; never uses a production candidate library."""

import os
import json
import shutil
import stat
from pathlib import Path

import pytest

from cryoxplorer.execution import execute_local
from cryoxplorer.records import artifact_path, candidate_records, formula_paths
from cryoxplorer.relaxation.config import DEFAULT_MODEL_PATH, get_relaxation_config
from cryoxplorer.workflow import RunOptions, prepare_run


@pytest.mark.skipif(os.environ.get("CRYOX_RUN_AP_INTEGRATION") != "1", reason="Requires explicit native opt-in")
def test_native_search_preserves_initial_candidate_and_convergence_metadata(tmp_path):
    if not shutil.which("buildcell") or not DEFAULT_MODEL_PATH.is_file():
        pytest.skip("Requires buildcell and the local model checkpoint")
    executable = os.environ.get("CRYOX_AP", "ap")
    if shutil.which(executable) is None:
        pytest.skip("Requires AP")
    seed = tmp_path / "seed.cell"
    seed.write_text("#VARVOL=20\n#MINSEP=1.5\n#NFORM=1\n#SYMMOPS=1\n")
    root = prepare_run(tmp_path / "run", get_relaxation_config(max_iterations=2, keep=True),
                       RunOptions(target_successes=None, max_attempts=2, candidate_timeout=90),
                       formulas=["Si"], seed_cell=seed, ap_executable=executable, output_dir=tmp_path / "structures")
    execute_local(root)
    records = candidate_records(root / "Si")
    log = (formula_paths(root / "Si")[1] / "ap.log").read_text()
    assert len(records) == 2, log[-8000:]
    assert all(row["status"] in {"CONVERGED", "NONCONVERGED"} for row in records), log[-8000:]
    assert log.count('"event": "ap_end"') == 2
    start = next(json.loads(line) for line in log.splitlines() if line.startswith('{"event": "ap_start"'))
    assert stat.S_IMODE(Path(start['environment']['SYMMETRIX_JIT_CACHE']).stat().st_mode) == 0o700
    assert artifact_path(root / "Si", records[0]["input_path"]).stat().st_size > 0
    assert artifact_path(root / "Si", records[0]["extxyz_path"]).is_file()
