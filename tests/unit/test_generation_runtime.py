from types import SimpleNamespace

import pytest

from cryoxplorer.generation import runtime
from cryoxplorer.records import read_run
from cryoxplorer.relaxation.config import RelaxationConfig


def spec(*, generation=None, device="cpu", mode="search"):
    return {
        "mode": mode,
        "generation_kind": "candidates",
        "generator_config": {"runtime": generation or {}},
        "relaxation": RelaxationConfig("torch_sim", "torch-sim:mace:unused", device=device).to_dict(),
    }


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        {"unknown": 1},
        {"omp_threads": True},
        {"mkl_threads": 0},
        {"timeout": -1},
        {"timeout": float("nan")},
        {"device": "cuda:2"},
        {"cuda_visible_devices": "0"},
        {"env": {"OMP_NUM_THREADS": "8"}},
        {"env": {"PYTHONPATH": "injection"}},
        {"env": {"A": 2}},
        {"python": "/does/not/exist"},
    ],
)
def test_invalid_runtime_rejected(tmp_path, data):
    with pytest.raises(ValueError):
        runtime.normalize_runtime(data, tmp_path)


def test_threads_and_environments_are_stage_specific(monkeypatch):
    monkeypatch.setenv("SYMMETRIX_BACKEND", "cuda13")
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "2")
    request = spec(generation={"omp_threads": 4, "mkl_threads": 2, "env": {"SAMPLER_FLAG": "yes"}}, device="cuda")
    env = runtime.environment(request)
    assert env["OMP_NUM_THREADS"] == "4" and env["MKL_NUM_THREADS"] == "2"
    assert env["CUDA_VISIBLE_DEVICES"] == "" and env["SAMPLER_FLAG"] == "yes"
    assert "SYMMETRIX_BACKEND" not in env
    assert runtime.resource_requirements(request) == {"threads": 4, "uses_cuda": True}
    assert request["relaxation"]["omp_num_threads"] == 1


def test_pure_generation_does_not_validate_relaxation_gpu(monkeypatch):
    request = spec(mode="generate", device="cuda")
    monkeypatch.setattr(runtime, "validate_cuda", lambda *args: pytest.fail("Irrelevant relaxation device"))
    assert runtime.environment(request)["CUDA_VISIBLE_DEVICES"] == ""
    assert not runtime.resource_requirements(request)["uses_cuda"]


@pytest.mark.parametrize("relax_device", ["cpu", "cuda"])
def test_generation_gpu_visibility_with_cpu_or_gpu_relaxation(monkeypatch, relax_device):
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "1")
    monkeypatch.setattr(runtime.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="0, GPU-a\n1, GPU-b\n"))
    request = spec(generation={"device": "cuda", "cuda_visible_devices": "GPU-b"}, device=relax_device)
    assert runtime.environment(request)["CUDA_VISIBLE_DEVICES"] == "GPU-b"
    assert runtime.resource_requirements(request)["uses_cuda"]
    request["generator_config"]["runtime"]["cuda_visible_devices"] = "0"
    with pytest.raises(ValueError, match="expand"):
        runtime.environment(request)


def test_missing_gpu_is_a_clear_error(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError("nvidia-smi")

    monkeypatch.setattr(runtime.subprocess, "run", missing)
    with pytest.raises(ValueError, match="no usable"):
        runtime.environment(spec(generation={"device": "cuda"}))


def test_slurm_checks_union_resources_without_gpu_probe(task_setup, monkeypatch):
    from cryoxplorer.generation.registry import GENERATORS, GeneratorSpec
    from cryoxplorer.slurm.execution import SlurmOptions, submit

    monkeypatch.setitem(
        GENERATORS,
        "p2-fake",
        GeneratorSpec(
            "candidates",
            "p2_fake_adapter",
            ("formula", "chemical_system", "unconditional", "property"),
            devices=("cpu", "cuda"),
        ),
    )
    create, _, _, _ = task_setup
    root = create(runtime={"omp_threads": 3, "device": "cuda"})
    monkeypatch.setattr(runtime, "validate_cuda", lambda *args: pytest.fail("No GPU probe on submit node"))
    with pytest.raises(ValueError, match="thread budget"):
        submit(root, 1, SlurmOptions(cpus_per_task=1, gres="gpu:1"), dry_run=True)
    with pytest.raises(ValueError, match="GPU"):
        submit(root, 1, SlurmOptions(cpus_per_task=3), dry_run=True)
    (command,) = submit(root, 1, SlurmOptions(cpus_per_task=3, gres="gpu:1"), dry_run=True)
    assert "--cpus-per-task=3" in command and "--gres=gpu:1" in command
    with pytest.raises(ValueError, match="GPU"):
        submit(root, 1, SlurmOptions(cpus_per_task=3, gres="gpu:0"), dry_run=True)


def test_local_rejects_gpu_parallelism(task_setup, monkeypatch):
    from cryoxplorer.execution import execute_local
    from cryoxplorer.generation.registry import GENERATORS, GeneratorSpec

    monkeypatch.setitem(
        GENERATORS,
        "p2-fake",
        GeneratorSpec(
            "candidates",
            "p2_fake_adapter",
            ("formula", "chemical_system", "unconditional", "property"),
            devices=("cpu", "cuda"),
        ),
    )
    create, _, _, _ = task_setup
    root = create(runtime={"device": "cuda"})
    with pytest.raises(ValueError, match="workers=1"):
        execute_local(root, 2, no_progress=True)


def test_runtime_loader_keeps_adapter_settings_separate(tmp_path):
    from cryoxplorer.config.generators import load_generator_config

    config = tmp_path / "airss.yaml"
    config.write_text("seed_cell: seed.cell\nruntime:\n  omp_threads: 2\n  env: {MY_OPTION: value}\n")
    settings = load_generator_config("airss", config)
    assert settings["runtime"]["omp_threads"] == 2
    config.write_text("runtime: null\n")
    with pytest.raises(ValueError):
        load_generator_config("airss", config)


def test_cpu_only_generator_cannot_claim_gpu(task_setup):
    create, _, _, _ = task_setup
    with pytest.raises(ValueError, match="generation device"):
        create(runtime={"device": "cuda"})


def test_local_cpu_budget_rejects_oversubscription(task_setup, monkeypatch):
    from cryoxplorer.execution import execute_local

    create, _, _, _ = task_setup
    root = create(runtime={"omp_threads": 2})
    monkeypatch.setattr(runtime.os, "sched_getaffinity", lambda _: {0})
    with pytest.raises(ValueError, match="logical CPUs"):
        execute_local(root, 1, no_progress=True)


def test_nonexecutable_python_is_rejected(tmp_path):
    path = tmp_path / "python"
    path.write_text("not executable")
    path.chmod(0o600)
    with pytest.raises(ValueError, match="not executable"):
        runtime.normalize_runtime({"python": str(path)}, tmp_path)


def test_pure_cpu_generation_auto_threads_ignore_relaxation_cuda(task_setup):
    create, _, _, _ = task_setup
    config = RelaxationConfig("torch_sim", "torch-sim:mace:unused", device="cuda")
    root = create(runtime={"omp_threads": 1}, relaxation_config=config, auto_threads=True)
    resources = runtime.resource_requirements(read_run(root)["spec"])
    assert resources["uses_cuda"] is False


def test_gpu_only_adapter_requires_explicit_device(task_setup, monkeypatch):
    from cryoxplorer.generation.registry import GENERATORS, GeneratorSpec

    create, _, _, _ = task_setup
    monkeypatch.setitem(
        GENERATORS,
        "p2-fake",
        GeneratorSpec(
            "candidates",
            "p2_fake_adapter",
            ("formula", "chemical_system", "unconditional", "property"),
            devices=("cuda",),
        ),
    )
    with pytest.raises(ValueError, match="generation device"):
        create()
