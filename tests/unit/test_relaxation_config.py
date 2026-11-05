import pytest

from cryoxplorer.relaxation import RelaxationConfig, get_relaxation_config


@pytest.mark.parametrize('backend,prefix', [('symmetrix', 'ase:symmetrix:'), ('ase', 'ase:mace.'),
                                          ('torch_sim', 'torch-sim:mace:')])
def test_presets_share_validated_configuration(backend, prefix):
    config = get_relaxation_config(backend)
    assert config.calculator.startswith(prefix)
    assert config.omp_num_threads == config.mkl_num_threads == 1
    assert config.local_model_path().name == '2023-12-03-mace-128-L1_epoch-199.model'


@pytest.mark.parametrize('backend,calculator', [('symmetrix', 'ase:other'), ('ase', 'ase:symmetrix:model'),
                                              ('torch_sim', 'ase:other'), ('unknown', 'ase:other')])
def test_wrong_calculator_or_unknown_backend_is_rejected(backend, calculator):
    with pytest.raises(ValueError):
        RelaxationConfig(backend, calculator)


@pytest.mark.parametrize('setting', [{'fmax': 0}, {'fmax': float('nan')}, {'max_iterations': True},
                                    {'batch_size': 0}, {'omp_num_threads': 0}, {'mkl_num_threads': -1},
                                    {'device': 'cuda'}, {'optimizer': 'unknown'}, {'keep': 'yes'}])
def test_invalid_scientific_or_resource_settings(setting):
    with pytest.raises(ValueError):
        RelaxationConfig('symmetrix', 'ase:symmetrix:model', **setting)


def test_environment_is_scoped_and_preserves_precise_slurm_identity(monkeypatch):
    monkeypatch.setenv('OMP_NUM_THREADS', '8')
    monkeypatch.setenv('SLURM_ARRAY_JOB_ID', '100')
    monkeypatch.setenv('SLURM_ARRAY_TASK_ID', '3')
    config = get_relaxation_config(omp_num_threads=2)
    environment = config.environment()
    assert environment['OMP_NUM_THREADS'] == environment['KOKKOS_NUM_THREADS'] == '2'
    assert environment['SLURM_JOB_ID'] == '100_3'
    import os
    assert os.environ['OMP_NUM_THREADS'] == '8'


def test_gpu_and_vectorized_options_are_explicit():
    config = get_relaxation_config('torch_sim', device='cuda:0', batch_size=8)
    assert config.uses_cuda and config.batch_size == 8
