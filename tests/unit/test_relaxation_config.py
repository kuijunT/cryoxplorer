import pytest

from airss_benchmark.relaxation import RelaxationConfig, get_relaxation_config


def test_torch_sim_config_accepts_device_and_batch_size() -> None:
    config = RelaxationConfig(
        backend="torch_sim", calculator="torch-sim:mace:medium-mpa-0", device="cpu", batch_size=8
    )

    assert config.device == "cpu"
    assert config.batch_size == 8


@pytest.mark.parametrize(
    ("backend", "calculator"),
    [
        ("torch_sim", "ase:mace.calculators:MACECalculator@model"),
        ("ase", "torch-sim:mace:medium-mpa-0"),
        ("ase", "ase:symmetrix:model"),
        ("symmetrix", "ase:mace.calculators:MACECalculator@model"),
    ],
)
def test_config_rejects_calculator_for_wrong_backend(backend: str, calculator: str) -> None:
    with pytest.raises(ValueError, match="calculator"):
        RelaxationConfig(backend=backend, calculator=calculator)


def test_non_torch_backend_rejects_torch_options() -> None:
    with pytest.raises(ValueError, match="仅适用于 torch_sim"):
        RelaxationConfig(backend="symmetrix", calculator="ase:symmetrix:model", batch_size=2)


def test_non_symmetrix_backend_rejects_symmetrix_cache() -> None:
    with pytest.raises(ValueError, match="symmetrix_cache"):
        RelaxationConfig(backend="ase", calculator="ase:mace.calculators:MACECalculator@model", symmetrix_cache="cache")


@pytest.mark.parametrize("field_value", [0, -1])
def test_config_rejects_invalid_batch_size(field_value: int) -> None:
    with pytest.raises(ValueError, match="batch_size"):
        RelaxationConfig(backend="torch_sim", calculator="torch-sim:mace:model", batch_size=field_value)


def test_get_relaxation_config_returns_ready_to_use_presets() -> None:
    torch_config = get_relaxation_config()
    ase_config = get_relaxation_config("ase")
    symmetrix_config = get_relaxation_config("symmetrix")

    assert torch_config.backend == "torch_sim"
    assert torch_config.device == "cpu"
    assert torch_config.batch_size == 4
    assert torch_config.shard_size == 100
    assert not torch_config.keep
    assert torch_config.omp_num_threads == 1
    assert torch_config.mkl_num_threads == 1
    assert torch_config.calculator.endswith("/data/model/2023-12-03-mace-128-L1_epoch-199.model")
    assert ase_config.calculator.startswith("ase:mace.calculators:MACECalculator@")
    assert ase_config.omp_num_threads == 1
    assert ase_config.mkl_num_threads == 1
    assert not ase_config.keep
    assert symmetrix_config.calculator.startswith("ase:symmetrix:")
    assert symmetrix_config.omp_num_threads == 1
    assert symmetrix_config.mkl_num_threads == 1
    assert not symmetrix_config.keep
    assert symmetrix_config.symmetrix_cache is not None


def test_get_relaxation_config_rejects_unknown_backend() -> None:
    with pytest.raises(ValueError, match="backend"):
        get_relaxation_config("unknown")


@pytest.mark.parametrize("field_value", [0, -1])
def test_config_rejects_invalid_shard_size(field_value: int) -> None:
    with pytest.raises(ValueError, match="shard_size"):
        RelaxationConfig(backend="torch_sim", calculator="torch-sim:mace:model", shard_size=field_value)


@pytest.mark.parametrize("field_value", [0, -1])
def test_config_rejects_invalid_process_chunk_size(field_value: int) -> None:
    with pytest.raises(ValueError, match="process_chunk_size"):
        RelaxationConfig(backend="symmetrix", calculator="ase:symmetrix:model", process_chunk_size=field_value)


def test_config_rejects_missing_explicit_local_model(tmp_path) -> None:
    config = RelaxationConfig(
        backend="torch_sim", calculator=f"torch-sim:mace:{tmp_path / 'missing.model'}", device="cpu"
    )

    with pytest.raises(FileNotFoundError, match="本地模型文件不存在"):
        config.validate_local_assets()
