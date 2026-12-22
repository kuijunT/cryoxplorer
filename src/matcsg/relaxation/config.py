"""Validated AP calculator settings shared by search and frozen-input replay."""

import math
import os
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[3] / "data/model/2023-12-03-mace-128-L1_epoch-199.model"
PRESETS = {
    "symmetrix": "ase:symmetrix:{model}",
    "ase": "ase:mace.calculators:MACECalculator@{model}",
    "torch_sim": "torch-sim:mace:{model}",
}


@dataclass(frozen=True)
class RelaxationConfig:
    backend: str
    calculator: str
    optimizer: str = "FIRE"
    fmax: float = 0.1
    max_iterations: int = 200
    pressure_gpa: float = 0.001
    omp_num_threads: int = 1
    mkl_num_threads: int = 1
    batch_size: int = 1
    device: str = "cpu"
    keep: bool = False

    def __post_init__(self):
        if self.backend not in PRESETS or not isinstance(self.calculator, str) or not self.calculator:
            raise ValueError("Unknown backend or empty calculator")
        prefixes = {"symmetrix": "ase:symmetrix:", "ase": "ase:", "torch_sim": "torch-sim:"}
        if not self.calculator.startswith(prefixes[self.backend]):
            raise ValueError("Calculator does not match backend")
        if self.backend == "ase" and self.calculator.startswith("ase:symmetrix:"):
            raise ValueError("Select the symmetrix preset explicitly")
        if self.optimizer not in {"FIRE", "BFGS"}:
            raise ValueError("Unknown optimizer")
        for key in ("omp_num_threads", "mkl_num_threads", "batch_size", "max_iterations"):
            value = getattr(self, key)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{key} must be a positive integer")
        if (
            not isinstance(self.keep, bool)
            or not isinstance(self.device, str)
            or self.device not in {"cpu", "cuda"}
            and not self.device.startswith("cuda:")
        ):
            raise ValueError("Invalid keep/device setting")
        for key in ("fmax", "pressure_gpa"):
            value = getattr(self, key)
            if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
                raise ValueError(f"{key} must be finite")
        if self.fmax <= 0 or self.backend != "torch_sim" and self.batch_size != 1:
            raise ValueError("Only torch_sim supports batch options")
        if self.backend == "ase" and self.device != "cpu":
            raise ValueError("The ASE preset only supports device=cpu")
        if self.backend == "symmetrix" and self.device not in {"cpu", "cuda"}:
            raise ValueError("Symmetrix supports device=cpu or cuda; indexed CUDA devices are not supported")

    @property
    def uses_cuda(self):
        return self.backend in {"symmetrix", "torch_sim"} and self.device.startswith("cuda")

    def to_dict(self):
        return asdict(self)

    def local_model_path(self):
        text = self.calculator
        if self.backend == "symmetrix":
            text = text.removeprefix("ase:symmetrix:")
        elif self.backend == "torch_sim":
            text = text.removeprefix("torch-sim:mace:")
        elif "@" in text:
            text = text.rsplit("@", 1)[1]
        else:
            return None
        path = Path(text).expanduser()
        return path.resolve() if path.is_file() or path.is_absolute() else None

    def command_options(self):
        command = [
            "--calculator",
            self.calculator,
            "--optimizer",
            self.optimizer,
            "--fmax",
            str(self.fmax),
            "--max-iterations",
            str(self.max_iterations),
            "--pressure",
            str(self.pressure_gpa),
        ]
        if self.backend == "torch_sim":
            command.extend(["--device", self.device])
        return command

    def environment(self, *, for_relaxation=True):
        env = os.environ.copy()
        env.update(
            OMP_NUM_THREADS=str(self.omp_num_threads),
            MKL_NUM_THREADS=str(self.mkl_num_threads),
            OPENBLAS_NUM_THREADS="1",
            NUMEXPR_NUM_THREADS="1",
            OMP_PLACES="threads",
        )
        for key in ("GOMP_CPU_AFFINITY", "KMP_AFFINITY"):
            env.pop(key, None)
        if self.backend == "symmetrix":
            if for_relaxation:
                selector = "cpu"
                if self.device == "cuda":
                    from symmetrix import __version__
                    from symmetrix.backend_loader import select_backend

                    selected = select_backend(__version__, request="auto")
                    if selected.backend != "cuda":
                        raise ValueError(
                            "Symmetrix device=cuda requires a compatible visible CUDA backend; refusing CPU fallback"
                        )
                    selector = selected.selector
                env["SYMMETRIX_BACKEND"] = selector
            env["KOKKOS_NUM_THREADS"] = str(self.omp_num_threads)
            env.setdefault("OMP_PROC_BIND", "spread")
        if env.get("SLURM_ARRAY_JOB_ID") and env.get("SLURM_ARRAY_TASK_ID") is not None:
            env["SLURM_JOB_ID"] = f"{env['SLURM_ARRAY_JOB_ID']}_{env['SLURM_ARRAY_TASK_ID']}"
        return env


def get_relaxation_config(backend="symmetrix", model=None, **options):
    if backend not in PRESETS:
        raise ValueError(f"Unknown backend: {backend}")
    return RelaxationConfig(backend, PRESETS[backend].format(model=model or DEFAULT_MODEL_PATH), **options)
