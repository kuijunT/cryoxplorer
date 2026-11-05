"""Verify cached descriptor sources against immutable commits and current structure bytes."""
import hashlib
import json
from pathlib import Path
import sys
import csv

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'src'))
from cryoxplorer.records import candidate_records

HERE = Path(__file__).resolve().parent
DATA = ROOT/'reports/matching/20261103-104209-L1-L3-L5-L8-both'
CACHE = ROOT/'reports/csp-analysis-20261102/shards'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    checked = 0
    formula_rows = []
    for level in ['L1','L3','L5','L8']:
        print('Verify source bytes:',level,flush=True)
        with (DATA/level/'matches.csv').open() as handle:
            matches=list(csv.DictReader(handle))
        expected={(r['formula'],r['candidate_id'],r['stage']):Path(r['candidate_path'])
                  for r in matches if r['evaluation']=='evaluated'}
        run=ROOT/'data/imported_runs'/f'{level}_1000'
        with (DATA/'inputs'/f'{level}.csv').open(encoding='utf-8-sig') as handle:
            from cryoxplorer.datasets.schema import normalize_formula
            formulas=[normalize_formula(r['formula']) for r in csv.DictReader(handle)]
        for formula in formulas:
            metadata=json.loads((CACHE/f'{level}-{formula}.json').read_text())['summary']
            records=candidate_records(run/formula,verify=False)
            current=hashlib.sha256(json.dumps(records,sort_keys=True).encode()).hexdigest()
            assert current==metadata['record_set_sha256'],(level,formula,'record snapshot changed')
            for record in records:
                for stage,key in [('generation','input'),('relax','result')]:
                    path=expected.get((formula,record['candidate_id'],stage))
                    if path is None:
                        continue
                    assert digest(path)==record[key+'_sha256'],path
                    checked+=1
            formula_rows.append(dict(level=level,formula=formula,records=len(records),record_set_sha256=current))
    assert checked==223008,checked
    report=dict(candidate_stage_files_rehashed=checked,formula_record_sets_verified=len(formula_rows),
                all_unchanged_since_geometry_cache=True,formula_records=formula_rows)
    (HERE/'source_verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    manifest_path=HERE/'analysis_manifest.json'
    manifest=json.loads(manifest_path.read_text())
    manifest['source_candidate_files_rehashed']=True
    manifest['source_verification_sha256']=digest(HERE/'source_verification.json')
    manifest['limitations']='Observational associations; candidates clustered by formula; unknown excluded from feature rates.'
    manifest_path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print('Verified',checked,'structures',flush=True)


if __name__=='__main__':
    main()
