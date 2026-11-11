"""Bounded preparation child, invoked by the existing formula worker, never by a scheduler."""

import argparse
import hashlib
from pathlib import Path

from cryoxplorer.generation.registry import generator_assets, prepare_generator
from cryoxplorer.records import canonical, digest, read_run, write_json


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("formula")
    parser.add_argument("work", type=Path)
    args = parser.parse_args(argv)
    record = read_run(args.run)
    spec = record["spec"]
    if generator_assets(spec["generator"], spec["generator_config"]) != spec["generator_assets"]:
        raise ValueError("Generator resources changed since run preparation")
    result = prepare_generator(spec["generator"], spec["generation_formulas"][args.formula], None,
                               args.work, spec["generator_config"], num_structures=spec.get("num_structures"))
    if result["kind"] != "candidates" or not result["cells"]:
        raise ValueError("Generator produced no candidate CELL files")
    resources = result.get("resource_sha256", {})
    if (generator_assets(spec["generator"], spec["generator_config"]) != spec["generator_assets"]
            or any(resources.get(path) != value for path, value in spec["generator_assets"].items())):
        raise ValueError("Generator resources changed since run preparation")
    state = {"config_hash": record["config_hash"], "formula": args.formula,
             "resources": resources, "generated_count": result.get("generated_count", len(result["cells"])),
             "entries": [{"path": str(path.relative_to(args.work)), "sha256": digest(path)}
                         for path in result["cells"]]}
    if result.get("candidate_errors"):
        state["candidate_errors"] = result["candidate_errors"]
    state["preparation_hash"] = hashlib.sha256(canonical(state).encode()).hexdigest()
    # This last atomic checkpoint freezes CELL identity; optional sidecars are deliberately excluded.
    write_json(args.work / "prepared.json", state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
