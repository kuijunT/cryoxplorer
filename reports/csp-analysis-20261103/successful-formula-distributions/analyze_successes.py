"""Formula-level distributions of successful Generation and Relaxation tasks."""
from pathlib import Path
import hashlib
import json
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
import numpy as np
import pandas as pd

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
DATA=ROOT/'reports/matching/20261103-104209-L1-L3-L5-L8-both'
FEATURES_PATH=HERE.parent/'structural-analysis/formula_features.csv'
sys.path.insert(0,str(HERE.parent/'structural-analysis'))
from analyze import style
from cryoxplorer.datasets.schema import normalize_formula

LEVELS=['L1','L3','L5','L8']
STAGES=['generation','relax']
RELAX_LABELS={'L1':'L1','L3':'L2','L5':'L3','L8':'L4'}
NUMERIC=['n_atoms','n_inequivalent_sites','n_elements','primitive_atoms','spacegroup','symmetry_operations']
SYSTEMS=['cubic','tetragonal','hexagonal','trigonal','orthorhombic','monoclinic','triclinic']
HASHES={}


def read(path,**kwargs):
    HASHES[str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
    return pd.read_csv(path,**kwargs)


def plot_distributions(detail, stages=STAGES, levels=LEVELS, destination=None, population='successful formulas',
                       filename_suffix='successful_formula_distributions'):
    style()
    for stage in stages:
        directory=(destination if destination is not None else HERE/'figures')/stage
        directory.mkdir(parents=True,exist_ok=True)
        for level in levels:
            group=detail[detail.level.eq(level)&detail.stage.eq(stage)]
            display_level=RELAX_LABELS.get(level,level) if stage=='relax' else level
            n=len(group)
            fig,axes=plt.subplots(2,2,figsize=(10.4,6.7),layout='constrained')
            stage_name={'generation':'Generation','relax':'Converged relaxation','reference':'MP reference dataset'}[stage]
            fig.suptitle(f'{display_level} | {stage_name} | {population.capitalize()}: n={n}',fontsize=16)
            for ax,(field,label) in zip(axes.flat,[('n_atoms','MP reference-cell atoms (CSV n_atoms)'),
                                                   ('n_inequivalent_sites','MP inequivalent sites (CSV)'),
                                                   ('n_elements','Number of elements (CSV)'),
                                                   ('crystal_system','MP reference crystal system (CSV)')]):
                ax.set_xlabel(label);ax.set_ylabel(f'Number of {population}')
                ax.yaxis.set_major_locator(MaxNLocator(integer=True));ax.grid(axis='y',alpha=.15)
                if n==0:
                    ax.text(.5,.5,'No successful formulas (n=0)\nDistribution undefined',ha='center',va='center',
                            transform=ax.transAxes,color='#64748B',fontsize=12)
                    ax.set_xticks([]);ax.set_yticks([])
                    continue
                all_level=detail[detail.level.eq(level)]
                domain=SYSTEMS if field=='crystal_system' else sorted(all_level[field].unique())
                counts=group[field].value_counts().reindex(domain,fill_value=0)
                x=np.arange(len(domain))
                ax.bar(x,counts,width=.68,color='#2563EB' if stage=='relax' else '#0D9488',zorder=3)
                for index,count in enumerate(counts):
                    if count:ax.text(index,count+.15,str(count),ha='center',fontsize=11)
                labels=['Cubic','Tetrag.','Hexag.','Trig.','Ortho.','Monocl.','Tricl.'] if field=='crystal_system' else [str(int(v)) for v in domain]
                ax.set_xticks(x,labels,rotation=25 if field=='crystal_system' else 0)
                # Same metric/level axis across the two stages supports a direct visual comparison.
                peak=max(all_level.groupby(['stage',field]).size().max(),1)
                ax.set_ylim(0,peak*1.23+1)
            fig.savefig(directory/f'{display_level}_{filename_suffix}.png',dpi=220,bbox_inches='tight')
            fig.savefig(directory/f'{display_level}_{filename_suffix}.pdf',bbox_inches='tight')
            plt.close(fig)


def main():
    features=read(FEATURES_PATH)
    assert not features.duplicated(['level','formula']).any()
    successful=[];summary=[];distribution=[];issues=[]
    for level in LEVELS:
        inputs=read(DATA/'inputs'/f'{level}.csv')
        inputs['csv_formula']=inputs.formula
        inputs['formula']=inputs.formula.map(normalize_formula)
        assert not inputs.formula.duplicated().any()
        outcomes=read(DATA/level/'formula_summary.csv',keep_default_na=False)
        assert not outcomes.duplicated(['formula','stage']).any()
        meta=features[features.level.eq(level)][['formula','reference_cif','primitive_atoms','spacegroup',
                                                'symmetry_operations','feature_status']]
        joined=inputs.merge(meta,on=['formula','reference_cif'],how='left',validate='one_to_one',indicator=True)
        assert joined._merge.eq('both').all() and joined.feature_status.eq('evaluated').all()
        for stage in STAGES:
            status=outcomes[outcomes.stage.eq(stage)].copy()
            assert set(status.formula)==set(inputs.formula)
            comparison=status.merge(features[features.level.eq(level)][['formula',stage+'_status']],on='formula')
            assert comparison.status.eq(comparison[stage+'_status']).all()
            hits=status[status.status.eq('success')]
            group=joined.merge(hits[['formula','candidate_count','evaluated_count','match_count']],on='formula',
                               how='inner',validate='one_to_one').drop(columns='_merge')
            group['level']=level;group['stage']=stage
            successful.append(group)
            row=dict(level=level,stage=stage,total_formulas=len(inputs),successful_formulas=len(group),
                     failed_formulas=int(status.status.eq('fail').sum()),unknown_formulas=int(status.status.eq('unknown').sum()))
            row['formula_success_pct']=100*len(group)/len(inputs)
            row['distribution_status']='evaluated' if len(group) else 'no_successful_formulas'
            row['crystal_system_counts']=json.dumps(group.crystal_system.value_counts().to_dict(),sort_keys=True)
            for field in NUMERIC:
                vals=pd.to_numeric(group[field],errors='coerce')
                row[field+'_valid_n']=int(vals.notna().sum())
                for stat,value in [('min',vals.min()),('max',vals.max()),('median',vals.median())]:
                    row[field+'_'+stat]=value
                if vals.isna().any():
                    issues.append(dict(level=level,stage=stage,feature=field,missing_count=int(vals.isna().sum())))
            summary.append(row)
            for field in NUMERIC+['crystal_system']:
                domain=(SYSTEMS if field=='crystal_system' else sorted(joined[field].dropna().unique()))
                counts=group[field].value_counts()
                valid_n=int(group[field].notna().sum())
                for value in domain:
                    count=int(counts.get(value,0))
                    distribution.append(dict(level=level,stage=stage,feature=field,value=value,
                                             successful_formula_total=len(group),valid_feature_n=valid_n,
                                             formula_count=count,
                                             percentage_of_successful_formulas=100*count/len(group) if len(group) else np.nan,
                                             distribution_status='evaluated' if valid_n else 'no_successful_formulas'))
    detail=pd.concat(successful,ignore_index=True)
    summary=pd.DataFrame(summary)
    dist=pd.DataFrame(distribution)
    assert summary.successful_formulas.tolist()==[24,42,10,25,1,7,0,1]
    assert len(detail)==110 and not detail.duplicated(['level','stage','formula']).any()
    assert len(issues)==0
    columns=['level','stage','formula','csv_formula','material_id','n_atoms','n_inequivalent_sites','n_elements',
             'crystal_system','complexity_score','primitive_atoms','spacegroup','symmetry_operations',
             'candidate_count','evaluated_count','match_count','reference_cif']
    detail[columns].to_csv(HERE/'successful_formulas.csv',index=False,encoding='utf-8-sig')
    summary.to_csv(HERE/'successful_formula_summary.csv',index=False,encoding='utf-8-sig')
    dist.to_csv(HERE/'successful_formula_distributions.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(issues,columns=['level','stage','feature','missing_count']).to_csv(HERE/'issues.csv',index=False)
    plot_distributions(detail)
    for (level,stage,field),group in dist.groupby(['level','stage','feature']):
        expected=int(summary[(summary.level==level)&(summary.stage==stage)].successful_formulas.iloc[0])
        assert group.formula_count.sum()==expected,(level,stage,field)
        if expected:assert abs(group.percentage_of_successful_formulas.sum()-100)<1e-8
        else:assert group.percentage_of_successful_formulas.isna().all()
    for path,expected in HASHES.items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest()==expected
    validation=dict(sources_sha256=HASHES,formula_stage_rows=len(detail),unique_successful_formulas=detail.formula.nunique(),
                    stage_counts=summary[['level','stage','successful_formulas']].to_dict('records'),
                    missing_features=0,formula_stage_duplicates=0,figure_count=8,
                    formats=['PNG','PDF'],all_frequency_sums_checked=True,
                    zero_success_distribution='L8 generation: empty, percentages undefined, not missing',
                    primary_atom_count='input MP reference cell n_atoms from CSV; not candidate-cell or primitive atoms',
                    inequivalent_sites='CSV n_inequivalent_sites, not individual equivalent-atom multiplicities',
                    relax_display_labels=RELAX_LABELS,ppt_modified=False)
    (HERE/'validation.json').write_text(json.dumps(validation,ensure_ascii=False,indent=2)+'\n')
    print(summary[['level','stage','successful_formulas','n_atoms_min','n_atoms_max','n_inequivalent_sites_min',
                   'n_inequivalent_sites_max','n_elements_min','n_elements_max']].to_string(index=False))


if __name__=='__main__':
    main()
