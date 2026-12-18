"""Bounded preparation child, invoked by the existing formula worker, never by a scheduler."""

import argparse
import hashlib
from pathlib import Path

from cryoxplorer.generation.registry import generator_assets, prepare_generator, prepare_task
from cryoxplorer.records import canonical, digest, read_run, write_json


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("formula")
    parser.add_argument("work", type=Path)
    parser.add_argument("--external-result", action="store_true")
    args = parser.parse_args(argv)
    record = read_run(args.run)
    spec = record["spec"]
    if generator_assets(spec["generator"], spec["generator_config"]) != spec["generator_assets"]:
        raise ValueError("Generator resources changed since run preparation")
    if args.external_result:
        from cryoxplorer.generation.runtime import finish_external

        finish_external(record, args.formula, args.work)
        return 0
    if "tasks" in spec:
        result = prepare_task(
            spec["tasks"][args.formula],
            None,
            args.work,
            spec["generator_config"],
            num_structures=spec.get("num_structures"),
        )
    else:
        result = prepare_generator(
            spec["generator"],
            spec["generation_formulas"][args.formula],
            None,
            args.work,
            spec["generator_config"],
            num_structures=spec.get("num_structures"),
        )
    return write_prepared(record, args.formula, args.work, result)


def write_prepared(record, key, work, result):
    """One finalizer for in-process and external candidate delivery; scientific metadata stays optional."""
    spec = record["spec"]
    if result["kind"] != "candidates" or not result["cells"]:
        raise ValueError("Generator produced no candidate CELL files")
    resources = result.get("resource_sha256", {})
    if generator_assets(spec["generator"], spec["generator_config"]) != spec["generator_assets"] or any(
        resources.get(path) != value for path, value in spec["generator_assets"].items()
    ):
        raise ValueError("Generator resources changed since run preparation")
    state = {
        "config_hash": record["config_hash"],
        ("task_id" if "tasks" in spec else "formula"): key,
        "resources": resources,
        "generated_count": result.get("generated_count", len(result["cells"])),
        "entries": [{"path": str(path.relative_to(work)), "sha256": digest(path)} for path in result["cells"]],
    }
    if "tasks" in spec:
        from cryoxplorer.candidates import inspect_input
        from cryoxplorer.records import component

        for path, entry in zip(result["cells"], state["entries"]):
            info, error = inspect_input(path, spec, key)
            entry.update(candidate_id=component(path.stem), input_info=info, input_error=error)
    if result.get("candidate_errors"):
        state["candidate_errors"] = result["candidate_errors"]
    if "excluded_space_groups" in result:
        state["excluded_space_groups"] = result["excluded_space_groups"]
    state["preparation_hash"] = hashlib.sha256(canonical(state).encode()).hexdigest()
    # This last atomic checkpoint freezes CELL identity; optional sidecars are deliberately excluded.
    write_json(work / "prepared.json", state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
