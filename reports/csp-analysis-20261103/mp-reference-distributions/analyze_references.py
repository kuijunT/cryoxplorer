"""Reference-dataset distributions: all 178 MP formulas, independent of match outcome."""
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'successful-formula-distributions'))
from analyze_successes import DATA, RELAX_LABELS, NUMERIC, SYSTEMS, plot_distributions


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    sources={}
    def read(path):
        sources[str(path)]=sha(path)
        return pd.read_csv(path)
    from cryoxplorer.datasets.schema import normalize_formula
    inputs=[]
    for level in ['L1','L3','L5','L8']:
        data=read(DATA/'inputs'/f'{level}.csv')
        data['level']=level
        data['csv_formula']=data.formula
        data['formula']=data.formula.map(normalize_formula)
        data['display_level']=RELAX_LABELS[level]
        inputs.append(data)
    data=pd.concat(inputs,ignore_index=True)
    features=read(HERE.parent/'structural-analysis/formula_features.csv')
    extras=['level','formula','material_id','primitive_atoms','spacegroup','symmetry_operations',
            'generation_status','relax_status','feature_status']
    data=data.merge(features[extras],on=['level','formula','material_id'],how='left',validate='one_to_one',indicator=True)
    assert data._merge.eq('both').all() and data.feature_status.eq('evaluated').all()
    data=data.drop(columns='_merge')
    assert len(data)==data.formula.nunique()==data.material_id.nunique()==178
    assert data.groupby('level').size().to_dict()=={'L1':45,'L3':45,'L5':44,'L8':44}
    assert data.generation_status.eq('success').sum()==35 and data.relax_status.eq('success').sum()==75
    assert data.relax_status.eq('unknown').sum()==1
    fields=NUMERIC+['crystal_system']
    issues=[]
    for field in fields:
        if data[field].isna().any():
            issues.append(dict(feature=field,missing_count=int(data[field].isna().sum())))
    assert not issues
    data.to_csv(HERE/'mp_reference_formulas.csv',index=False,encoding='utf-8-sig')
    rows=[]
    for field in fields:
        domain=SYSTEMS if field=='crystal_system' else sorted(data[field].unique())
        counts=data[field].value_counts()
        for value in domain:
            count=int(counts.get(value,0))
            rows.append(dict(feature=field,value=value,formula_count=count,
                             percentage_of_all_formulas=100*count/len(data),total_formulas=len(data)))
    frequencies=pd.DataFrame(rows)
    frequencies.to_csv(HERE/'mp_reference_distributions.csv',index=False,encoding='utf-8-sig')
    rows=[]
    for field in [f for f in NUMERIC if f!='spacegroup']+['complexity_score']:
        values=data[field]
        rows.append(dict(feature=field,n=len(values),minimum=values.min(),q1=values.quantile(.25),median=values.median(),
                         q3=values.quantile(.75),maximum=values.max(),mean=values.mean()))
    summary=pd.DataFrame(rows)
    summary.to_csv(HERE/'mp_reference_summary.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(issues,columns=['feature','missing_count']).to_csv(HERE/'issues.csv',index=False)
    protected={str(p):sha(p) for p in (HERE.parent/'successful-formula-distributions/figures').rglob('*') if p.is_file()}
    plot_distributions(data.assign(level='ALL',stage='reference'),stages=['reference'],levels=['ALL'],
                       destination=HERE/'figures',population='reference formulas',
                       filename_suffix='mp_reference_formula_distributions')
    for field,group in frequencies.groupby('feature'):
        assert group.formula_count.sum()==178
        assert abs(group.percentage_of_all_formulas.sum()-100)<1e-8
    for path,digest in {**sources,**protected}.items():assert sha(Path(path))==digest,path
    validation=dict(formula_total=178,unique_formulas=178,unique_material_ids=178,missing_features=0,
                    all_match_outcomes_included=True,relax_success=75,relax_fail=102,relax_unknown=1,
                    frequency_sum_per_feature=178,existing_success_figures_unchanged=True,source_sha256=sources,
                    atom_count='CSV reference-cell atoms, with primitive_atoms in detail and summary',
                    display_mapping=RELAX_LABELS,original_levels_preserved=True)
    (HERE/'validation.json').write_text(json.dumps(validation,ensure_ascii=False,indent=2)+'\n')
    print(summary.to_string(index=False))
    print(frequencies[frequencies.feature.eq('crystal_system')].to_string(index=False))


if __name__=='__main__':
    main()
