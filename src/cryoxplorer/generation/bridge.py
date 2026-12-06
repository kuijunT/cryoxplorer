"""Standalone stdlib-only candidate bridge; run by the selected external Python, without Core installed."""

import hashlib
import importlib
import json
import os
import sys
import tempfile
import traceback
from pathlib import Path


def digest(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def main(filename):
    request = json.loads(Path(filename).read_text())
    if request["version"] != 1:
        raise ValueError("Unsupported generation bridge request")
    info = {"executable": sys.executable, "prefix": sys.prefix, "version": list(sys.version_info[:3])}
    if info != request["python_info"]:
        raise ValueError("External Python environment differs from the prepared interpreter")
    expected = request["resource_sha256"]
    if any(digest(path) != value for path, value in expected.items()):
        raise ValueError("Generator resources changed before external preparation")
    adapter = importlib.import_module(request["adapter"])
    work = Path(request["work"])
    task = request["task"]
    if task is not None and hasattr(adapter, "prepare_task"):
        result = adapter.prepare_task(task, None, work, request["config"], request["num_structures"])
    else:
        formula = task["conditions"]["formula"] if task is not None else request["formula"]
        result = adapter.prepare(formula, None, work, request["config"], request["num_structures"])
    if not isinstance(result, dict) or result.get("kind") != "candidates" or not result.get("cells"):
        raise ValueError("External Generator must return nonempty candidate CELLs")
    resources = {**expected, **result.get("resource_sha256", {})}
    if any(digest(path) != value for path, value in resources.items()):
        raise ValueError("Generator resources changed during external preparation")
    response = {
        "version": 1,
        "cells": [str(Path(path).relative_to(work)) for path in result["cells"]],
        "resource_sha256": resources,
        "generated_count": result.get("generated_count", len(result["cells"])),
        "candidate_errors": result.get("candidate_errors", []),
        "python_info": info,
    }
    # IPC only; Core validates structures and writes the authoritative prepared checkpoint.
    with tempfile.NamedTemporaryFile(mode="w", dir=work, prefix=".bridge-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(response, stream, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    temporary.replace(work / "bridge-result.json")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1]))
    except Exception as error:
        print(
            json.dumps({"event": "generator_error", "type": type(error).__name__, "message": str(error)}),
            file=sys.stderr,
            flush=True,
        )
        traceback.print_exc()
        raise SystemExit(2 if isinstance(error, ImportError) else 1)
