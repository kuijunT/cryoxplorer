"""Pure-stdlib fake sampler copied only into a disposable venv, never production-installed."""

import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path


def prepare_task(request, template, workdir, config, num_structures=None):
    mode = os.environ.get("P3_MODE", "good")
    audit = {
        "prefix": sys.prefix,
        "executable": sys.executable,
        "core_available": importlib.util.find_spec("cryoxplorer") is not None,
        "threads": os.environ.get("OMP_NUM_THREADS"),
        "mkl": os.environ.get("MKL_NUM_THREADS"),
        "visible": os.environ.get("CUDA_VISIBLE_DEVICES"),
        "device": os.environ.get("CRYOX_GENERATOR_DEVICE"),
        "path_python": shutil.which("python"),
        "pid": os.getpid(),
        "mode": mode,
        "cpus": sorted(os.sched_getaffinity(0)),
    }
    with Path(os.environ["P3_CALLS"]).open("a") as stream:
        stream.write(json.dumps(audit) + "\n")
    if mode == "missing":
        # Deliberately absent dependency: importing it must raise ModuleNotFoundError.
        import _cryox_p3_dependency_deliberately_absent  # noqa: F401
    if mode == "fail":
        raise RuntimeError("deliberate external sampler failure")
    if mode in {"ignore", "tree", "orphan"}:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    if mode in {"tree", "orphan"}:
        _child = subprocess.Popen(
            [
                sys.executable,
                "-I",
                "-c",
                "import os,signal,time; from pathlib import Path; signal.signal(signal.SIGTERM,signal.SIG_IGN); "
                "Path(os.environ['P3_CHILD']).write_text(str(os.getpid())); time.sleep(3600)",
            ]
        )
        while not Path(os.environ["P3_CHILD"]).exists():
            time.sleep(0.005)
    if mode in {"slow", "ignore", "tree"}:
        Path(os.environ["P3_READY"]).write_text(str(os.getpid()))
        time.sleep(3600)
    formulas = [request["conditions"]["formula"]] * 2 if request["generation_mode"] == "formula" else ["Li2O", "LiO"]
    paths = []
    target = workdir / "candidates"
    target.mkdir()
    for i, formula in enumerate(formulas[:num_structures] if num_structures is not None else formulas):
        species = {"Li2O": ["Li", "Li", "O"], "LiO": ["Li", "O"], "Si": ["Si"]}[formula]
        path = target / f"candidate-{i + 1:03d}.cell"
        path.write_text(
            "%BLOCK LATTICE_CART\n5 0 0\n0 5 0\n0 0 5\n%ENDBLOCK LATTICE_CART\n"
            "%BLOCK POSITIONS_FRAC\n"
            + "".join(f"{s} {j / len(species):.16f} 0 0\n" for j, s in enumerate(species))
            + "%ENDBLOCK POSITIONS_FRAC\n"
        )
        paths.append(path)
    return {"kind": "candidates", "cells": paths, "generated_count": 2}


def prepare(formula, template, workdir, config, num_structures=None):
    return prepare_task(
        {"generation_mode": "formula", "conditions": {"formula": formula}}, template, workdir, config, num_structures
    )
