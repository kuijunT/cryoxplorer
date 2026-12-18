"""Process-local timing probes for the isolated Si benchmark AP and worker."""

import ctypes
import functools
import importlib.machinery
import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path


class Trace:
    """Collect nested wall and process CPU intervals without writing in the hot loop."""

    def __init__(self):
        self.rows = []
        self.stack = []
        self.native = ""

    @contextmanager
    def span(self, name, **fields):
        """Charge each directly nested interval once. Time units are seconds."""
        start = time.perf_counter()
        cpu = time.process_time()
        row: dict = dict(name=name, native=self.native, start=start, child=0.0, child_cpu=0.0, **fields)
        self.stack.append(row)
        try:
            yield row
        finally:
            wall = time.perf_counter() - start
            used = time.process_time() - cpu
            self.stack.pop()
            row.update(wall=wall, cpu=used, own=wall - row.pop("child"), own_cpu=used - row.pop("child_cpu"))
            if self.stack:
                self.stack[-1]["child"] += wall
                self.stack[-1]["child_cpu"] += used
            self.rows.append(row)

    def wrap(self, owner, method, label):
        """Time a function in a disposable benchmark process."""
        original = getattr(owner, method)

        @functools.wraps(original)
        def wrapped(*args, **kwargs):
            with self.span(label):
                return original(*args, **kwargs)

        setattr(owner, method, wrapped)


class APTrace(Trace):
    """Instrument imports only when loaded by the regular AIRSSpy execution path."""

    modules = {
        "airsspy.cli.cmd_run",
        "airsspy.jf.runners",
        "airsspy.jf.ml_runners",
        "symmetrix.calculator",
        "symmetrix.jit",
        "symmetrix.extract_mace_data",
        "ase.optimize.fire",
        "ase.io.trajectory",
    }

    def __init__(self, *, detailed=False):
        super().__init__()
        self.detailed = detailed
        self.samples = {}
        self.sync = None
        self.step_start = 0.0
        self.iteration = 0

    def find_spec(self, fullname, path, target=None):
        """Install hooks immediately after import, before other modules bind aliases."""
        if fullname not in self.modules:
            return None
        spec = importlib.machinery.PathFinder.find_spec(fullname, path, target)
        if spec is None:
            return None
        loader = spec.loader
        execute = getattr(loader, "exec_module")

        def load(module):
            with self.span("imports", module=fullname):
                execute(module)
            self._install(module)

        setattr(loader, "exec_module", load)
        return spec

    def _install(self, module):
        match module.__name__:
            case "airsspy.cli.cmd_run":
                original = module._collect_result

                def collect(*args, **kwargs):
                    self.native = args[0] if args else kwargs["struct_name"]
                    try:
                        with self.span("res"):
                            return original(*args, **kwargs)
                    finally:
                        self.native = ""

                module._collect_result = collect
            case "airsspy.jf.runners":
                self.wrap(module, "run_buildcell", "buildcell")
            case "airsspy.jf.ml_runners":
                self._relaxation(module)
            case "symmetrix.extract_mace_data":
                self.wrap(module, "extract_mace_data", "extract")
            case "symmetrix.calculator":
                self._calculator(module.Symmetrix)
            case "symmetrix.jit":
                prepare = module._prepare_compiled_artifact

                def artifact(*args, **kwargs):
                    with self.span("jit", artifact=kwargs["artifact_name"]) as row:
                        result = prepare(*args, **kwargs)
                        row.update(status=result.status, key=result.cache_key)
                        return result

                module._prepare_compiled_artifact = artifact
            case "ase.optimize.fire":
                self._fire(module.FIRE)
            case "ase.io.trajectory":
                self.wrap(module.TrajectoryWriter, "write", "trajectory")

    def _relaxation(self, module):
        self.wrap(module, "_structure_input_to_atoms", "cell")
        self.wrap(module, "_resolve_calculator", "resolve")
        self.wrap(module, "_symmetrix_model_file", "model")
        run = module.AirssMlRelaxRunner.run

        def candidate(runner, struct_name, structure_input):
            self.native = struct_name
            self.iteration = 0
            try:
                with self.span("candidate"):
                    return run(runner, struct_name, structure_input)
            finally:
                self.native = ""

        module.AirssMlRelaxRunner.run = candidate

    def _fire(self, cls):
        run, log = cls.run, cls.log

        def fire(optimizer, *args, **kwargs):
            with self.span("fire") as row:
                self.step_start = time.perf_counter()
                result = run(optimizer, *args, **kwargs)
                row["steps"] = optimizer.nsteps
                return result

        def iteration(optimizer, *args, **kwargs):
            now = time.perf_counter()
            # Step boundaries overlap calculator spans and must never be summed with them.
            self.rows.append(
                dict(
                    name="iteration",
                    native=self.native,
                    step=optimizer.nsteps,
                    start=self.step_start,
                    wall=now - self.step_start,
                )
            )
            self.step_start = now
            self.iteration = optimizer.nsteps + 1
            return log(optimizer, *args, **kwargs)

        cls.run, cls.log = fire, iteration

    def _synchronize(self):
        if os.environ["SYMMETRIX_BACKEND"] != "cpu":
            if self.sync is None:
                self.sync = ctypes.CDLL("libcudart.so").cudaDeviceSynchronize
            code = self.sync()
            if code:
                raise RuntimeError(f"CUDA synchronization failed ({code})")

    def _calculator(self, cls):
        init, calculate = cls.__init__, cls.calculate
        if self.detailed:
            self._inner(cls, "_mace_inputs", "neighbors")
            self._inner(cls, "_compute_mace", "mace")
            self._inner(cls, "_collect_mace_results", "collect")

        def initialize(calc, *args, **kwargs):
            with self.span("calculator") as row:
                init(calc, *args, **kwargs)
                self._synchronize()
                row["precision"] = str(calc._dtype)

        def evaluate(calc, *args, **kwargs):
            first = self.native not in self.samples
            with self.span("first" if first else "evaluate", step=self.iteration):
                result = calculate(calc, *args, **kwargs)
                self._synchronize()
            # Keep only the two endpoints. Symmetrix creates a fresh results mapping.
            sample = {
                k: v.copy() if hasattr(v, "copy") else v
                for k, v in calc.results.items()
                if k in ("energy", "forces", "stress")
            }
            self.samples.setdefault(self.native, {"initial": sample})["final"] = sample
            return result

        cls.__init__, cls.calculate = initialize, evaluate

    def _inner(self, cls, method, label):
        """Separate exposed calculator calls in C/D, without assuming native kernel boundaries."""
        original = getattr(cls, method)

        def measured(*args, **kwargs):
            with self.span(label, step=self.iteration, parent=self.stack[-1]["name"]):
                result = original(*args, **kwargs)
                self._synchronize()
                return result

        setattr(cls, method, measured)


def profile_ap():
    """Invoke the installed AP entry point with temporary in-process probes."""
    target = Path(os.environ["BENCH_TRACE"])
    trace = APTrace(detailed=target.parent.name.startswith(("C", "D")))
    sys.meta_path.insert(0, trace)
    try:
        with trace.span("ap", pid=os.getpid(), backend=os.environ["SYMMETRIX_BACKEND"]):
            with trace.span("imports", module="airsspy.cli"):
                from airsspy.cli import cli
            trace.wrap(cli, "get_command", "imports")
            cli()
    finally:
        with target.open("a") as stream:
            json.dump(
                dict(rows=trace.rows, samples=trace.samples), stream, default=lambda x: x.tolist(), allow_nan=False
            )
            stream.write("\n")
