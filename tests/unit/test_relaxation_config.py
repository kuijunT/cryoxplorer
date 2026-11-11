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
                                    {'device': 'cuda:0'}, {'optimizer': 'unknown'}, {'keep': 'yes'}])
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


@pytest.mark.parametrize('parent_backend', [None, 'auto', 'cuda13-sm89'])
def test_symmetrix_cpu_is_explicit_and_does_not_mutate_parent(monkeypatch, parent_backend):
    import os

    if parent_backend is None:
        monkeypatch.delenv('SYMMETRIX_BACKEND', raising=False)
    else:
        monkeypatch.setenv('SYMMETRIX_BACKEND', parent_backend)
    environment = get_relaxation_config().environment()
    assert environment['SYMMETRIX_BACKEND'] == 'cpu'
    assert os.environ.get('SYMMETRIX_BACKEND') == parent_backend


@pytest.mark.parametrize('backend', ['ase', 'torch_sim'])
def test_other_backends_do_not_override_symmetrix_environment(monkeypatch, backend):
    monkeypatch.setenv('SYMMETRIX_BACKEND', 'cuda13-sm89')
    config = get_relaxation_config(backend, **({'device': 'cuda:0'} if backend == 'torch_sim' else {}))
    assert config.environment()['SYMMETRIX_BACKEND'] == 'cuda13-sm89'


@pytest.mark.parametrize('backend', ['cpu', 'cuda', 'hip'])
def test_symmetrix_cuda_uses_native_selector_and_never_falls_back(monkeypatch, backend):
    import os
    from types import SimpleNamespace
    from symmetrix import backend_loader

    calls = []

    def select(version, request):
        calls.append(request)
        return SimpleNamespace(backend=backend, selector='cuda13-sm89')

    monkeypatch.setattr(backend_loader, 'select_backend', select)
    monkeypatch.setenv('SYMMETRIX_BACKEND', 'cpu')
    config = get_relaxation_config('symmetrix', device='cuda')
    assert config.uses_cuda
    if backend == 'cuda':
        assert config.environment()['SYMMETRIX_BACKEND'] == 'cuda13-sm89'
    else:
        with pytest.raises(ValueError, match='refusing CPU fallback'):
            config.environment()
    assert calls == ['auto']
    assert os.environ['SYMMETRIX_BACKEND'] == 'cpu'


def test_generation_environment_does_not_resolve_symmetrix_gpu(monkeypatch):
    from symmetrix import backend_loader

    def unexpected(*args, **kwargs):
        pytest.fail('Pure generation must not resolve a relaxation backend')

    monkeypatch.setattr(backend_loader, 'select_backend', unexpected)
    monkeypatch.delenv('SYMMETRIX_BACKEND', raising=False)
    config = get_relaxation_config('symmetrix', device='cuda')
    assert 'SYMMETRIX_BACKEND' not in config.environment(for_relaxation=False)


def test_symmetrix_cuda_backend_resolution_errors_are_not_ignored(monkeypatch):
    from symmetrix import backend_loader

    def unavailable(*args, **kwargs):
        raise ImportError('incompatible native backend')

    monkeypatch.setattr(backend_loader, 'select_backend', unavailable)
    with pytest.raises(ImportError, match='incompatible native backend'):
        get_relaxation_config('symmetrix', device='cuda').environment()


def test_symmetrix_cuda_reuses_gpu_execution_guards(make_run):
    import hashlib
    from cryoxplorer.execution import execute_local
    from cryoxplorer.records import canonical, read_run, write_json
    from cryoxplorer.slurm.execution import submit

    root = make_run(target=None, max_attempts=1)
    record = read_run(root)
    record['spec']['relaxation']['device'] = 'cuda'
    record['config_hash'] = hashlib.sha256(canonical(record['spec']).encode()).hexdigest()
    write_json(root / 'run.json', record)
    with pytest.raises(ValueError, match='workers=1'):
        execute_local(root, workers=2)
    with pytest.raises(ValueError, match='Slurm GPU resource'):
        submit(root)
