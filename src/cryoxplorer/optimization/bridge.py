"""Short-lived AP adapter for opt-in cache sharing and initialization diagnostics.

Only used for the active environment's own AIRSSpy console script. The installed
packages, optimizer and calculator lifecycle are unchanged.
"""

from __future__ import annotations

import importlib
import os
import runpy
import sys
import time
from pathlib import Path

from cryoxplorer.optimization.cache import fingerprint, model_snapshot, private_dir, publish_lock, versions
from cryoxplorer.store.common import digest, write_json


def _install_model(runners, work, events):
    original = runners._symmetrix_model_file
    memo = {}
    checkpoint = os.environ["CRYOX_CHECKPOINT_SHA256"]

    def model(model_id, calc_kwargs):
        species = calc_kwargs.get("species")
        if not species or not Path(model_id).is_file():
            return original(model_id, calc_kwargs)
        identity = {
            "format": 1,
            "checkpoint": checkpoint,
            "species": list(map(int, species)),
            "head": calc_kwargs.get("head"),
            "num_spline_points": calc_kwargs.get("num_spline_points"),
            "dtype": str(calc_kwargs.get("dtype")),
            "versions": versions(),
        }
        key = fingerprint(identity)
        if key in memo:
            return memo[key]
        if digest(Path(model_id)) != checkpoint:
            raise ValueError("Checkpoint changed during initialization")

        def convert(folder):
            # The native converter owns its JSON filename and serialization.
            prior = os.environ["AIRSSPY_SYMMETRIX_CACHE"]
            try:
                os.environ["AIRSSPY_SYMMETRIX_CACHE"] = str(folder)
                return original(model_id, calc_kwargs)
            finally:
                os.environ["AIRSSPY_SYMMETRIX_CACHE"] = prior

        start = time.monotonic()
        path, status, reason = model_snapshot(identity, work, convert)
        events.append(dict(kind="model", key=key, status=status, reason=reason, seconds=time.monotonic() - start))
        memo[key] = path
        return path

    runners._symmetrix_model_file = model


def _install_jit(jit, events):
    original = jit._prepare_compiled_artifact

    def prepare(*args, **kwargs):
        start = time.monotonic()
        root = private_dir(jit.jit_cache_root(kwargs.get("cache_root")))
        # Symmetrix validates the full ABI, flags and target on every call, but
        # simultaneous cold misses can each compile before one wins publication.
        # This coarser lock protects only the build window, never selects an artifact.
        key = fingerprint([kwargs.get("artifact_name"), args[0] if args else kwargs["source"]])
        with publish_lock(root / f".cryox-{key}.lock"):
            waited = time.monotonic() - start
            result = original(*args, **kwargs)
        # The backend can quarantine a corrupt entry and successfully rebuild it.
        # Keep the cause, without logging compiler command lines or home directories.
        diagnostics = getattr(result, "diagnostics", ())
        invalid = any("invalid" in line.lower() for line in diagnostics)
        reason = getattr(result, "reason", None)
        if invalid:
            reason = "invalid_entry"
        elif any("published the JIT artifact first" in line for line in diagnostics):
            reason = "concurrent_build"
        elif waited > 0.5 and result.status == "cached":
            reason = "waited_for_builder"
        elif not reason:
            reason = {"built": "cache_miss", "cached": "verified"}.get(result.status)
        events.append(
            dict(
                kind="jit",
                name=kwargs.get("artifact_name"),
                status=result.status,
                key=result.cache_key,
                reason=reason,
                wait_seconds=waited,
                seconds=time.monotonic() - start,
            )
        )
        return result

    jit._prepare_compiled_artifact = prepare


def _capture_endpoints(runners, endpoints):
    """Keep the first and last energy, forces and stress for one fixed trial input."""
    resolve = runners._resolve_calculator

    def instrument(*args, **kwargs):
        calculator = resolve(*args, **kwargs)
        calculate = calculator.calculate

        def evaluate(*a, **kw):
            result = calculate(*a, **kw)
            sample = {}
            for key in ("energy", "forces", "stress"):
                value = calculator.results[key]
                sample[key] = value.copy() if hasattr(value, "copy") else value
            endpoints["dtype"] = str(calculator._dtype)
            endpoints.setdefault("initial", sample)
            endpoints["final"] = sample
            return result

        calculator.calculate = evaluate
        return calculator

    runners._resolve_calculator = instrument


def main():
    """Run the original AP launcher with process-local, version-gated instrumentation."""
    work = Path.cwd()
    events = []
    endpoints = {}
    sys.argv.pop(0)
    if versions()["airsspy"] == "0.1.4" and versions()["symmetrix-xl"] == "0.1.1":
        runners = importlib.import_module("airsspy.jf.ml_runners")
        jit = importlib.import_module("symmetrix.jit")
        if hasattr(runners, "_symmetrix_model_file"):
            _install_model(runners, work, events)
        if hasattr(jit, "_prepare_compiled_artifact"):
            _install_jit(jit, events)
        if os.environ.get("CRYOX_TRIAL") == "1":
            _capture_endpoints(runners, endpoints)
    try:
        runpy.run_path(sys.argv[0], run_name="__main__")
    finally:
        write_json(work / "initialization.json", events)
        if endpoints:
            for key in ("initial", "final"):
                endpoints[key] = {
                    name: value.tolist() if hasattr(value, "tolist") else value
                    for name, value in endpoints[key].items()
                }
            write_json(work / "endpoints.json", endpoints)


if __name__ == "__main__":
    main()
