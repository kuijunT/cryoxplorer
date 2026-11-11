from pathlib import Path
from importlib.metadata import distribution
import hashlib,importlib,json,subprocess
import cryoxplorer
from cryoxplorer.config.generators import load_generator_config
from cryoxplorer.relaxation.config import DEFAULT_MODEL_PATH
from cryoxplorer.records import candidate_records,formula_paths
from cryoxplorer.evaluation.matching import load_structure

root=Path('/home/taokuijun/cryoxplorer')
assert Path(cryoxplorer.__file__).is_relative_to(root)
assert Path(load_generator_config('airss')['seed_cell']).is_file()
assert DEFAULT_MODEL_PATH.is_relative_to(root) and DEFAULT_MODEL_PATH.is_file()
for name in ['cli','records','workflow','execution','ap','worker','generation.worker','generation.registry',
             'generation.tcsp','evaluation.matching','evaluation.selection','slurm.execution','slurm.status']:
    importlib.import_module('cryoxplorer.'+name)
assert (root/'src/cryoxplorer/generation/tcsp/LICENSE-TCSP.txt').is_file()
run=Path('/tmp/cryoxplorer-rename-real-flow-20261111/airss-run')
row=candidate_records(run/'Si')[0]
output,_=formula_paths(run/'Si')
reference=run.parent/'reference-Si.cif'
load_structure(output/row['input_path']).to(filename=str(reference))
inputs=run.parent/'reference-Si.csv'
inputs.write_text(f'formula,reference_cif\nSi,{reference}\n')
matched=run.parent/'matches.csv'
command=['/home/taokuijun/.Structure-search/bin/cryox','match','--csv',str(inputs),'--run',str(run),
         '--stage','both','--output',str(matched)]
result=subprocess.run(command,text=True,capture_output=True)
assert result.returncode==0,(result.stdout,result.stderr)
import csv
with matched.open() as f:matches=list(csv.DictReader(f))
assert any(r['stage']=='generation' and r['is_match'].lower()=='true' for r in matches),matches
info={'installed':json.loads(distribution('cryoxplorer').read_text('direct_url.json')),
      'version':distribution('cryoxplorer').version,'package':cryoxplorer.__file__,
      'seed':load_generator_config('airss')['seed_cell'],'default_model':str(DEFAULT_MODEL_PATH),
      'module_import_count':13,'match_rows':len(matches),'generation_self_reference_match':True,
      'note':'Relaxed candidate is NONCONVERGED after two test steps; default matching excludes it.'}
print(json.dumps(info,ensure_ascii=False))
Path('/tmp/cryoxplorer-rename-final-smoke-20261111.json').write_text(json.dumps(info,ensure_ascii=False,indent=2)+'\n')
