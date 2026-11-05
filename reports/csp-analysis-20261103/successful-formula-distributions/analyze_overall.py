"""Pool successful relaxation formulas across the four original source levels."""
import hashlib
import json
from pathlib import Path

import pandas as pd
from analyze_successes import HERE, NUMERIC, SYSTEMS, plot_distributions


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    path=HERE/'successful_formulas.csv'
    before=sha(path)
    protected={str(p):sha(p) for stage in ['generation','relax'] for p in (HERE/'figures'/stage).glob('*') if p.is_file()}
    data=pd.read_csv(path)
    group=data[data.stage.eq('relax')].copy()
    assert len(group)==75 and not group.formula.duplicated().any()
    assert group.groupby('level').size().to_dict()=={'L1':42,'L3':25,'L5':7,'L8':1}
    group.to_csv(HERE/'overall_relax_formulas.csv',index=False,encoding='utf-8-sig')
    rows=[]
    for field in NUMERIC+['crystal_system']:
        counts=group[field].value_counts()
        domain=SYSTEMS if field=='crystal_system' else sorted(group[field].unique())
        assert group[field].notna().all()
        for value in domain:
            count=int(counts.get(value,0))
            rows.append(dict(stage='relax',feature=field,value=value,formula_count=count,
                             percentage_of_successful_formulas=100*count/len(group),total_successful_formulas=len(group)))
    frequencies=pd.DataFrame(rows)
    frequencies.to_csv(HERE/'overall_relax_distributions.csv',index=False,encoding='utf-8-sig')
    summary=[]
    for field in [f for f in NUMERIC if f!='spacegroup']+['complexity_score']:
        values=group[field]
        summary.append(dict(feature=field,n=len(values),minimum=values.min(),q1=values.quantile(.25),
                            median=values.median(),q3=values.quantile(.75),maximum=values.max(),mean=values.mean()))
    pd.DataFrame(summary).to_csv(HERE/'overall_relax_summary.csv',index=False,encoding='utf-8-sig')
    plot_distributions(data.assign(level='ALL'),stages=['relax'],levels=['ALL'],destination=HERE/'figures/overall')
    for feature,counts in frequencies.groupby('feature'):
        assert counts.formula_count.sum()==75
        assert abs(counts.percentage_of_successful_formulas.sum()-100)<1e-8
    assert sha(path)==before
    for name,digest in protected.items():assert sha(Path(name))==digest,name
    validation=dict(stage='relax',unique_successful_formulas=75,source_sha256=before,
                    source_levels={'L1':42,'L3':25,'L5':7,'L8':1},display_levels={'L1':42,'L2':25,'L3':7,'L4':1},
                    atom_count='CSV MP reference-cell n_atoms; primitive_atoms provided separately',
                    each_feature_frequency_sum=75,source_and_individual_figures_unchanged=True)
    (HERE/'overall_relax_validation.json').write_text(json.dumps(validation,ensure_ascii=False,indent=2)+'\n')
    print(pd.DataFrame(summary).to_string(index=False))
    print(frequencies[frequencies.feature.eq('crystal_system')].to_string(index=False))


if __name__=='__main__':
    main()
