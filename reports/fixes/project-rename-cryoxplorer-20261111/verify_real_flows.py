import json, os, time
import cryoxplorer
assert str(cryoxplorer.__file__).startswith("/home/taokuijun/cryoxplorer/src/")
from pathlib import Path
from cryoxplorer.workflow import prepare_run, RunOptions, run_formula
from cryoxplorer.relaxation.config import get_relaxation_config
from cryoxplorer.execution import execute_local
from cryoxplorer.records import candidate_records, formula_paths, read_run

root=Path('/tmp/cryoxplorer-rename-real-flow-20261111')
root.mkdir(exist_ok=True)
config=get_relaxation_config(max_iterations=2, omp_num_threads=1,mkl_num_threads=1)
seed=root/'seed.cell'
seed.write_text('#VARVOL=20\n#MINSEP=1.5\n#NFORM=1\n#SYMMOPS=1\n')
results=[]
for generator,formula in [('airss','Si'),('tcsp','SrTiO3')]:
    start=time.monotonic()
    run=prepare_run(root/f'{generator}-run',config,RunOptions(num_structures=1,candidate_timeout=600),
                    formulas=[formula],generator=generator,topn=1 if generator=='tcsp' else None,
                    ap_executable="/home/taokuijun/.Structure-search/bin/ap",
                    seed_cell=seed if generator=='airss' else None,
                    output_dir=root/f'{generator}-structures')
    print('START',generator,run,flush=True)
    execute_local(run,workers=1,no_progress=True)
    rows=candidate_records(run/formula)
    log=(formula_paths(run/formula)[1]/'ap.log').read_text()
    assert len(rows)==1,log[-10000:]
    assert rows[0]['status'] in {'CONVERGED','NONCONVERGED'},rows
    assert 'FIRE:' in log
    assert '"SYMMETRIX_BACKEND": "cpu"' in log
    output,_=formula_paths(run/formula)
    assert not (output/'generation-orig').exists()
    assert 'original_path' not in rows[0]
    before={p:p.read_bytes() for p in (run/formula/'records').glob('a*.json')}
    outcome=run_formula(run,formula)
    assert before=={p:p.read_bytes() for p in before}
    results.append({'generator':generator,'formula':formula,'status':rows[0]['status'],
                    'attempted':outcome['attempted'],'seconds':time.monotonic()-start,'run':str(run)})
    print('PASS',results[-1],flush=True)
(root/'validation.json').write_text(json.dumps(results,indent=2))
