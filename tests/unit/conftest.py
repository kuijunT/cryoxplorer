import json
import sys
from pathlib import Path

import pytest

from cryoxplorer.records import canonical, write_json
from cryoxplorer.relaxation.config import get_relaxation_config
from cryoxplorer.workflow import RunOptions, prepare_run


@pytest.fixture
def fake_ap(tmp_path, monkeypatch):
    path = tmp_path / "ap"
    calls = tmp_path / "calls.jsonl"
    monkeypatch.setenv("FAKE_CALLS", str(calls))
    path.write_text(f'''#!{sys.executable}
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
    (work / (name + '.res')).write_text(text)
    (work / (name + '.extxyz')).write_text('kept final structure')
    print('FIRE: 0 00:00:00 -1 0.05', flush=True)
''')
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
        options = RunOptions(target, max_attempts, chunk, kwargs.pop("candidate_timeout", 10),
                             kwargs.pop("time_budget_seconds", None))
        prepare_run(root, config, options, formulas=formulas or ["Si"], seed_cell=seed,
                    ap_executable=str(executable), output_dir=tmp_path / f"structures-{index}", **kwargs)
        return root
    return create


@pytest.fixture
def result_store(tmp_path):
    """Construct a minimal new-format store for evaluation without starting a calculator."""
    import hashlib

    def create(formulas=("Si",)):
        root = tmp_path / "store"
        spec = {"formulas": list(formulas), "output_dir": str(tmp_path / "structures"),
                "relaxation": {"backend": "symmetrix"}, "mode": "search"}
        write_json(root / "run.json", {"schema_version": 2, "kind": "workflow", "spec": spec,
                                      "run_id": "fixture", "config_hash": hashlib.sha256(canonical(spec).encode()).hexdigest()})
        return root
    return create
