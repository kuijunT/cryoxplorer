"""The identical formula worker entry point for local and Slurm execution."""

import argparse
import signal
import threading
from pathlib import Path

from cryoxplorer.identity import execution_ids
from cryoxplorer.records import read_run
from cryoxplorer.workflow import run_formula, run_task


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--index", type=int, required=True)
    args = parser.parse_args(argv)
    cancelled = threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: cancelled.set())
    try:
        record = read_run(args.run)
        formulas = execution_ids(record["spec"])
        if not 0 <= args.index < len(formulas):
            raise ValueError("Worker index out of range")
        formula = formulas[args.index]
        result = (run_task if "tasks" in record["spec"] else run_formula)(args.run, formula, cancelled)
        print(
            f"{formula}: {result['status']} converged={result['converged']} attempted={result['attempted']} "
            f"reason={result['reason']}",
            flush=True,
        )
        return 0 if result["status"] == "DONE" else 130 if result["reason"] == "interrupted" else 1
    except (OSError, ValueError, RuntimeError) as error:
        print(f"error: {error}", flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
