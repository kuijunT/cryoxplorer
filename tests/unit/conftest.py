import hashlib
import sys
from pathlib import Path

import pytest

from cryoxplorer.records import SCHEMA, canonical, read_run, write_json
from cryoxplorer.relaxation.config import get_relaxation_config
from cryoxplorer.workflow import RunOptions, prepare_run


@pytest.fixture
def fake_ap(tmp_path, monkeypatch):
    path = tmp_path / "ap"
    calls = tmp_path / "calls.jsonl"
    monkeypatch.setenv("FAKE_CALLS", str(calls))
    path.write_text(f"""#!{sys.executable}
import json, os, sys, time
from pathlib import Path
if '--version' in sys.argv:
    print('fake-ap 1.0')
    raise SystemExit(0)
work = Path.cwd()
batch = json.loads((work / 'batch.json').read_text())
mode = os.environ.get('FAKE_MODE', 'good')
operation = sys.argv[2]
if mode == 'slow_generation':
    time.sleep(2)
if operation == 'search':
    candidates = []
    for index in range(batch['size']):
        attempt = batch['start'] + index
        name = batch['formula'] + '-' + str(attempt)
        raw = '%BLOCK LATTICE_CART\\n4 0 0\\n0 4 0\\n0 0 4\\n%ENDBLOCK LATTICE_CART\\n'
        raw += '%BLOCK POSITIONS_FRAC\\n' + batch['formula'] + ' 0 0 0\\n%ENDBLOCK POSITIONS_FRAC\\n'
        (work / (name + '.cell')).write_text(raw)
        (work / (name + '-orig.cell')).write_text(raw)
        candidates.append((name, attempt))
else:
    entries = {{entry['native']: entry['attempt'] for entry in batch['entries']}}
    candidates = [(path.stem, entries[path.stem]) for path in sorted((work / 'inputs').glob('*.cell'))]
with Path(os.environ['FAKE_CALLS']).open('a') as handle:
    handle.write(json.dumps(dict(pid=os.getpid(), operation=operation,
        attempts=[item[1] for item in candidates], formula=batch['formula'],
        cpus=sorted(os.sched_getaffinity(0)))) + '\\n')
if mode == 'environment':
    print('ModuleNotFoundError: fake calculator dependency', flush=True)
    raise SystemExit(0)
if mode == 'crash':
    raise SystemExit(9)
if mode == 'opaque':
    (work / 'unrelated.res').write_text('not an output of this invocation')
    raise SystemExit(0)
retained = []
for name, attempt in candidates:
    retained.append(bytearray(1024 * 1024))
    if mode == 'interrupt' and attempt == 2:
        Path(os.environ['FAKE_MARKER']).touch()
        time.sleep(60)
    if mode == 'slow':
        time.sleep(2)
    if mode == 'diverge' and attempt == 1:
        print('FIRE: 1 00:00:00 nan inf', flush=True)
        time.sleep(60)
    if '--build-only' in sys.argv:
        continue
    if mode == 'missing' and attempt == 2:
        print('FIRE: 0 00:00:00 -1 1.0', flush=True)
        continue
    if mode == 'candidate_error' and attempt == 1:
        print('FIRE: 0 00:00:00 -1 1.0', flush=True)
        print('Traceback: ValueError: invalid initial geometry', flush=True)
        continue
    converged = mode != 'never' and (mode != 'alternate' or attempt % 2 == 0)
    symbol = batch['formula']
    text = f'TITL {{name}} 0.001 64 -1 0 0 1 (P1)\\nREM ML Relax converged {{converged}}\\n'
    text += f'CELL 1 4 4 4 90 90 90\\nSFAC {{symbol}}\\n{{symbol}} 1 0 0 0 1\\nEND\\n'
    if os.environ.get('FAKE_PARSE_CELL') == '1':
        from ase.io import read
        atoms = read(work / 'inputs' / (name + '.cell'), format='castep-cell',
                     calculator_args={{'keyword_tolerance': 3}})
        symbols = atoms.get_chemical_symbols()
        species = list(dict.fromkeys(symbols))
        text = f'TITL {{name}} 0.001 {{atoms.get_volume():.16g}} -1 0 0 {{len(atoms)}} (P1)\\n'
        text += f'REM ML Relax converged {{converged}}\\nCELL 1 '
        text += ' '.join(f'{{value:.16g}}' for value in atoms.cell.cellpar()) + '\\n'
        text += 'SFAC ' + ' '.join(species) + '\\n'
        for index, (symbol, position) in enumerate(zip(symbols, atoms.get_scaled_positions()), 1):
            coords = ' '.join(f'{{value:.16g}}' for value in position)
            text += f'{{symbol}}{{index}} {{species.index(symbol) + 1}} {{coords}} 1\\n'
        text += 'END\\n'
    (work / (name + '.res')).write_text(text)
    (work / (name + '.extxyz')).write_text('kept final structure')
    print('FIRE: 0 00:00:00 -1 0.05', flush=True)
""")
    path.chmod(0o755)
    return path, calls


@pytest.fixture
def make_run(tmp_path, fake_ap):
    def create(*, target=2, max_attempts=10, chunk=1, formulas=None, **kwargs):
        executable, calls = fake_ap
        seed = tmp_path / "seed.cell"
        seed.write_text("#VARVOL=20\n")
        model = tmp_path / "model"
        model.write_bytes(b"frozen fake weights")
        config = get_relaxation_config("symmetrix", model=model)
        index = len(list(tmp_path.glob("run-*")))
        root = tmp_path / f"run-{index}"
        options = RunOptions(
            max_attempts,
            chunk,
            kwargs.pop("candidate_timeout", 10),
            kwargs.pop("max_running_time", kwargs.pop("time_budget_seconds", None)),
        )
        prepare_run(
            root,
            config,
            options,
            formulas=formulas or ["Si"],
            seed_cell=seed,
            ap_executable=str(executable),
            output_dir=tmp_path / f"structures-{index}",
            **kwargs,
        )
        if target is not None:
            # Disposable fixture: exercise unchanged success-target stopping semantics.
            record = read_run(root)
            spec = record["spec"]
            spec["target_successes"] = target
            spec["max_attempts"] = spec.pop("num_structures")
            spec["time_budget_seconds"] = spec.pop("max_running_time")
            record["config_hash"] = hashlib.sha256(canonical(spec).encode()).hexdigest()
            write_json(root / "run.json", record)
        return root

    return create


@pytest.fixture
def result_store(tmp_path):
    """Construct a minimal new-format store for evaluation without starting a calculator."""
    import hashlib

    def create(formulas=("Si",)):
        root = tmp_path / "store"
        spec = {
            "formulas": list(formulas),
            "output_dir": str(tmp_path / "structures"),
            "relaxation": {"backend": "symmetrix"},
            "mode": "search",
        }
        write_json(
            root / "run.json",
            {
                "schema_version": SCHEMA,
                "kind": "workflow",
                "spec": spec,
                "run_id": "fixture",
                "config_hash": hashlib.sha256(canonical(spec).encode()).hexdigest(),
            },
        )
        return root

    return create


@pytest.fixture
def task_setup(tmp_path, monkeypatch, fake_ap):
    import os

    import yaml

    from cryoxplorer import workflow
    from cryoxplorer.generation import registry
    from cryoxplorer.relaxation.config import RelaxationConfig

    adapters = Path(__file__).resolve().parents[1] / "fixtures/generators"
    monkeypatch.syspath_prepend(str(adapters))
    descriptor = registry.GeneratorSpec(
        "candidates", "p2_fake_adapter", ("formula", "chemical_system", "unconditional", "property")
    )
    monkeypatch.setitem(registry.GENERATORS, "p2-fake", descriptor)
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "sitecustomize.py").write_text(
        "from cryoxplorer.generation.registry import GENERATORS, GeneratorSpec\n"
        "GENERATORS['p2-fake'] = GeneratorSpec('candidates', 'p2_fake_adapter', "
        "('formula', 'chemical_system', 'unconditional', 'property'))\n"
    )
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(hooks), str(adapters), os.environ.get("PYTHONPATH", "")]))
    calls = tmp_path / "preparation-calls"
    monkeypatch.setenv("P2_FAKE_CALLS", str(calls))
    monkeypatch.setenv("FAKE_PARSE_CELL", "1")
    resource = tmp_path / "resource"
    resource.write_text("resource snapshot")
    config = tmp_path / "generator.yaml"
    task_file = tmp_path / "tasks.yaml"

    def create(
        *,
        compositions=None,
        mode="chemical_system",
        conditions=None,
        generate_only=True,
        ids=("sample-001",),
        num_structures=None,
        chunk_size=2,
        fail=False,
        runtime=None,
        relaxation_config=None,
        **kwargs,
    ):
        config.write_text(
            yaml.safe_dump(
                {
                    "resource_file": "resource",
                    "fail": fail,
                    **({"runtime": runtime} if runtime is not None else {}),
                    **({"compositions": compositions} if compositions is not None else {}),
                }
            )
        )
        if conditions is None:
            conditions = {"chemical_system": "Li-O"} if mode == "chemical_system" else {}
        task_file.write_text(
            yaml.safe_dump(
                {
                    "version": 1,
                    "generator": "p2-fake",
                    "generator_config": "generator.yaml",
                    "tasks": [{"task_id": key, "generation_mode": mode, "conditions": conditions} for key in ids],
                }
            )
        )
        index = len(list(tmp_path.glob("run-*")))
        return workflow.prepare_run(
            tmp_path / f"run-{index}",
            relaxation_config or RelaxationConfig("ase", "ase:fake"),
            workflow.RunOptions(num_structures, chunk_size, 20, kwargs.pop("max_running_time", None)),
            task_config=task_file,
            generate_only=generate_only,
            output_dir=tmp_path / f"output-{index}",
            ap_executable=str(fake_ap[0]),
            **kwargs,
        )

    return create, calls, resource, task_file
