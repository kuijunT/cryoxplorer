"""Validated relaxation settings and local presets for supported ML backends."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal


BackendName = Literal["torch_sim", "ase", "symmetrix"]
OptimizerName = Literal["FIRE", "BFGS"]
DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[3] / "data" / "model" / "2023-12-03-mace-128-L1_epoch-199.model"


@dataclass(frozen=True)
class RelaxationConfig:
    """Parameters supported by the current ``ap run relax`` CLI."""

    backend: BackendName
    calculator: str
    optimizer: OptimizerName = "FIRE"
    fmax: float = 0.1
    max_iterations: int = 200
    pressure_gpa: float = 0.0
    device: str | None = None
    batch_size: int = 1
    shard_size: int = 100
    process_chunk_size: int = 1
    omp_num_threads: int | None = None
    mkl_num_threads: int | None = None
    symmetrix_cache: str | None = None
    keep: bool = False
    pack: bool = True
    singlepoint: bool = False

    def __post_init__(self) -> None:
        if self.backend not in {"torch_sim", "ase", "symmetrix"}:
            raise ValueError(f"不支持的 backend：{self.backend}")
        if not self.calculator.strip():
            raise ValueError("calculator 不能为空。")
        if self.optimizer not in {"FIRE", "BFGS"}:
            raise ValueError(f"不支持的 optimizer：{self.optimizer}")
        if self.fmax <= 0:
            raise ValueError("fmax 必须大于 0。")
        if self.max_iterations < 1:
            raise ValueError("max_iterations 必须大于 0。")
        if self.batch_size < 1:
            raise ValueError("batch_size 必须大于 0。")
        if self.shard_size < 1:
            raise ValueError("shard_size 必须大于 0。")
        if self.process_chunk_size < 1:
            raise ValueError("process_chunk_size 必须大于 0。")
        if self.omp_num_threads is not None and self.omp_num_threads < 1:
            raise ValueError("omp_num_threads 必须大于 0。")
        if self.mkl_num_threads is not None and self.mkl_num_threads < 1:
            raise ValueError("mkl_num_threads 必须大于 0。")
        if self.backend != "symmetrix" and self.symmetrix_cache is not None:
            raise ValueError("symmetrix_cache 仅适用于 symmetrix 后端。")
        self._validate_calculator()
        if self.backend != "torch_sim" and (self.device is not None or self.batch_size != 1):
            raise ValueError("device 和 batch_size>1 仅适用于 torch_sim 后端。")

    def _validate_calculator(self) -> None:
        if self.backend == "torch_sim" and not self.calculator.startswith("torch-sim:"):
            raise ValueError("torch_sim 后端的 calculator 必须以 'torch-sim:' 开头。")
        if self.backend == "symmetrix" and not self.calculator.startswith("ase:symmetrix:"):
            raise ValueError("symmetrix 后端的 calculator 必须以 'ase:symmetrix:' 开头。")
        if self.backend == "ase" and (
            not self.calculator.startswith("ase:") or self.calculator.startswith("ase:symmetrix:")
        ):
            raise ValueError("ase 后端需要普通的 'ase:' calculator，不能使用 Symmetrix calculator。")

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def validate_local_assets(self) -> None:
        model_path = self._local_model_path()
        if model_path is not None and not model_path.is_file():
            raise FileNotFoundError(
                f"本地模型文件不存在：{model_path}。请在可联网的登录节点预先下载，再提交计算任务。"
            )

    def _local_model_path(self) -> Path | None:
        model = None
        if self.backend == "torch_sim" and self.calculator.startswith("torch-sim:mace:"):
            model = self.calculator.removeprefix("torch-sim:mace:")
        elif self.backend == "ase" and "@" in self.calculator:
            model = self.calculator.rsplit("@", maxsplit=1)[1]
        elif self.backend == "symmetrix":
            model = self.calculator.removeprefix("ase:symmetrix:")
        if model and Path(model).expanduser().is_absolute():
            return Path(model).expanduser().resolve()
        return None


def get_relaxation_config(backend: BackendName = "torch_sim") -> RelaxationConfig:
    """Return a ready-to-use local preset for one supported ML backend."""
    model_path = DEFAULT_MODEL_PATH
    if backend == "torch_sim":
        return RelaxationConfig(
            backend="torch_sim", calculator=f"torch-sim:mace:{model_path}", device="cpu", batch_size=4,
            omp_num_threads=1, mkl_num_threads=1
        )
    if backend == "ase":
        return RelaxationConfig(
            backend="ase", calculator=f"ase:mace.calculators:MACECalculator@{model_path}",
            omp_num_threads=1, mkl_num_threads=1
        )
    if backend == "symmetrix":
        return RelaxationConfig(
            backend="symmetrix", calculator=f"ase:symmetrix:{model_path}", omp_num_threads=1,
            mkl_num_threads=1, symmetrix_cache=str(Path.home() / ".cache" / "airsspy" / "symmetrix")
        )
    raise ValueError(f"不支持的 backend：{backend}")
