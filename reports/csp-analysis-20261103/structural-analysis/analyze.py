"""Analyze current RMS match outcomes; reuse geometry descriptors, never old match labels."""
from pathlib import Path
import hashlib
import json
import sys
import warnings

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
from csp_formula_report import reference_features, within_level_correlation
from cryoxplorer.datasets.schema import normalize_formula

HERE = Path(__file__).resolve().parent
DATA = ROOT / 'reports/matching/20261103-104209-L1-L3-L5-L8-both'
CACHE = ROOT / 'reports/csp-analysis-20261102/shards'
LEVELS = ['L1', 'L3', 'L5', 'L8']
FEATURES = ['primitive_atoms', 'elements', 'inequivalent_sites', 'symmetry_operations', 'complexity_score']
COLORS = ['#2563EB', '#0D9488', '#D97706', '#9333EA']
GROUPS = ['Direct', 'New after relax', 'Unmatched', 'Unknown']
HASHES, ISSUES = {}, []


def sha(path):
    value = hashlib.sha256(path.read_bytes()).hexdigest()
    HASHES[str(path)] = value
    return value


def load(path, **kwargs):
    sha(path)
    return pd.read_csv(path, **kwargs)


def wilson(k, n):
    if not n:
        return np.nan, np.nan
    z = 1.959963984540054
    p = k/n
    center = (p+z*z/(2*n))/(1+z*z/n)
    half = z*np.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    return 100*(center-half), 100*(center+half)


def rate_rows(df, field):
    rows = []
    for value, group in df.groupby(field, observed=True, sort=False):
        for stage in ['generation', 'relax']:
            status = group[stage+'_status']
            known = status.ne('unknown')
            k, n = status.eq('success').sum(), known.sum()
            low, high = wilson(k, n)
            rows.append(dict(feature=field, category=str(value), stage=stage, total=len(group),
                             known_n=n, unknown_n=(~known).sum(), successful=k, rate_pct=100*k/n if n else np.nan,
                             ci_low=low, ci_high=high))
    return pd.DataFrame(rows)


def analyze():
    inventory, candidate_frames = [], []
    refs_manifest = load(DATA/'reference_manifest.csv')
    refs_manifest['formula'] = refs_manifest.formula.map(normalize_formula)
    for level in LEVELS:
        print('Analyzing', level, flush=True)
        inputs = load(DATA/'inputs'/f'{level}.csv')
        inputs['formula'] = inputs.formula.map(normalize_formula)
        assert not inputs.formula.duplicated().any()
        matches = load(DATA/level/'matches.csv', keep_default_na=False, dtype={'is_match':str})
        assert not matches.duplicated(['formula', 'stage', 'candidate_id']).any()
        summary = load(DATA/level/'formula_summary.csv', keep_default_na=False)
        for meta in inputs.to_dict('records'):
            formula = meta['formula']
            group = matches[matches.formula.eq(formula)].copy()
            row = dict(level=level, formula=formula, material_id=meta['material_id'],
                       reference_cif=meta['reference_cif'], complexity_score=float(meta['complexity_score']))
            for stage in ['generation', 'relax']:
                part = group[group.stage.eq(stage)]
                assert len(part) and part.reference_path.eq(meta['reference_cif']).all()
                ok = part.evaluation.eq('evaluated') & part.is_match.isin(['True', 'False'])
                status = ('success' if part.is_match.eq('True').any() else
                          'fail' if ok.all() else 'unknown')
                old = summary[(summary.formula.eq(formula)) & (summary.stage.eq(stage))]
                assert len(old) == 1 and old.iloc[0].status == status
                row[stage+'_status'] = status
                row[stage+'_candidates'] = int(ok.sum())
                row[stage+'_hits'] = int(part.is_match.eq('True').sum())
            row['outcome_group'] = ('Direct' if row['generation_status']=='success' else
                                    'New after relax' if row['relax_status']=='success' else
                                    'Unmatched' if row['relax_status']=='fail' else 'Unknown')
            path = Path(meta['reference_cif'])
            expected = refs_manifest[(refs_manifest.level.eq(level)) & refs_manifest.formula.eq(formula)]
            assert len(expected) == 1 and sha(path) == expected.iloc[0].reference_sha256, (level,formula)
            try:
                with warnings.catch_warnings(record=True) as recorded:
                    warnings.simplefilter('always')
                    row.update(reference_features(path))
                for warning in recorded:
                    ISSUES.append(dict(level=level, formula=formula, scope='reference_warning', reason=str(warning.message)))
                row['feature_status'] = 'evaluated'
            except Exception as error:
                row['feature_status'] = 'error'
                ISSUES.append(dict(level=level, formula=formula, scope='reference_error', reason=repr(error)))
            inventory.append(row)
            # Reuse only cached crystallographic descriptors; old fit() outcomes are explicitly excluded.
            cache_path = CACHE/f'{level}-{formula}.csv.gz'
            cache_meta = CACHE/f'{level}-{formula}.json'
            sha(cache_meta)
            cached_meta = json.loads(cache_meta.read_text())['summary']
            assert cached_meta['reference_sha256'] == expected.iloc[0].reference_sha256
            assert row['spacegroup'] == cached_meta['ref_spacegroup_001']
            row['spacegroup_symprec010'] = cached_meta['ref_spacegroup_010']
            descriptors = load(cache_path, usecols=['candidate_id', 'stage', 'path', 'n_atoms', 'n_elements',
                              'spacegroup_001', 'spacegroup_010', 'crystal_system', 'inequivalent_sites', 'evaluation'])
            descriptors['stage'] = descriptors.stage.map({'generated':'generation', 'relaxed':'relax'})
            descriptors = descriptors.rename(columns={'evaluation':'cached_feature_evaluation', 'path':'cached_path'})
            valid = group[group.evaluation.eq('evaluated')].copy()
            joined = valid.merge(descriptors, on=['candidate_id', 'stage'], how='left', validate='one_to_one', indicator=True)
            assert joined._merge.eq('both').all()
            assert joined.candidate_path.eq(joined.cached_path).all()
            assert joined.is_match.isin(['True', 'False']).all()
            assert joined.loc[joined.stage.eq('relax'), 'relax_status'].eq('CONVERGED').all()
            joined['level'] = level
            joined['formula_group'] = row['outcome_group']
            candidate_frames.append(joined.drop(columns='_merge'))
            for field in ['n_atoms', 'spacegroup_001', 'spacegroup_010', 'inequivalent_sites']:
                bad = joined[field].isna()
                if bad.any():
                    ISSUES.append(dict(level=level, formula=formula, scope='candidate_'+field,
                                       reason=f'{bad.sum()} missing; omitted only from this feature denominator'))
    f = pd.DataFrame(inventory)
    c = pd.concat(candidate_frames, ignore_index=True)
    assert len(f) == 178 and not f.formula.duplicated().any() and not f.material_id.duplicated().any()
    assert len(c) == 223008 and c.is_match.eq('True').sum() == 1661
    assert f.outcome_group.value_counts().to_dict() == {'Unmatched':102, 'New after relax':40, 'Direct':35, 'Unknown':1}
    f.to_csv(HERE/'formula_features.csv', index=False)
    c.to_csv(HERE/'candidate_features.csv.gz', index=False)
    pd.DataFrame(ISSUES, columns=['level','formula','scope','reason']).to_csv(HERE/'issues.csv', index=False)
    return f, c


def statistics(f, c):
    valid = f[f.feature_status.eq('evaluated')].copy()
    rows = []
    for level, group in [('ALL', valid)] + [(l, valid[valid.level.eq(l)]) for l in LEVELS]:
        for feature in FEATURES + ['primitive_atoms_symprec010']:
            rows.append(dict(level=level, feature=feature, n=group[feature].count(),
                             median=group[feature].median(), q1=group[feature].quantile(.25),
                             q3=group[feature].quantile(.75), minimum=group[feature].min(), maximum=group[feature].max()))
    pd.DataFrame(rows).to_csv(HERE/'level_feature_summary.csv', index=False)
    rows=[]
    for label, group in valid.groupby('outcome_group'):
        for feature in FEATURES:
            rows.append(dict(group=label, feature=feature, n=group[feature].count(), median=group[feature].median(),
                             q1=group[feature].quantile(.25), q3=group[feature].quantile(.75)))
    pd.DataFrame(rows).to_csv(HERE/'outcome_feature_summary.csv', index=False)
    # Outcomes with absent converged endpoints are excluded from feature association denominators.
    rng = np.random.default_rng(20261103)
    associations=[]
    for stage in ['generation', 'relax']:
        known = valid[valid[stage+'_status'].ne('unknown')]
        y = known[stage+'_status'].eq('success').astype(float).to_numpy()
        levels = known.level.to_numpy()
        indices = [np.flatnonzero(levels == level) for level in LEVELS]
        for feature in FEATURES:
            x = known[feature].rank().to_numpy(dtype=float)
            raw = float(spearmanr(known[feature], y).statistic)
            xr, yr = x.copy(), y.copy()
            for idx in indices:
                xr[idx] -= xr[idx].mean()
                yr[idx] -= yr[idx].mean()
            adjusted = float(np.corrcoef(xr, yr)[0,1])
            null=[]
            for _ in range(4999):
                perm = yr.copy()
                for idx in indices:
                    perm[idx] = rng.permutation(yr[idx])
                null.append(float(np.corrcoef(xr, perm)[0,1]))
            p = (1+np.sum(np.abs(null) >= abs(adjusted)))/5000
            associations.append(dict(stage=stage, feature=feature, n=len(known), pooled_spearman=raw,
                                     within_level_rank_correlation=adjusted, stratified_permutation_p=p))
    stats = pd.DataFrame(associations)
    # Benjamini-Hochberg across all 10 exploratory feature/stage comparisons.
    order = np.argsort(stats.stratified_permutation_p.to_numpy())
    ranked = stats.stratified_permutation_p.to_numpy()[order]
    adjusted = np.minimum.accumulate((ranked*len(ranked)/np.arange(1,len(ranked)+1))[::-1])[::-1]
    q = np.empty(len(stats)); q[order] = np.minimum(adjusted,1)
    stats['bh_q_all_10_tests'] = q
    stats.to_csv(HERE/'feature_associations.csv', index=False)
    valid['atom_bin'] = pd.cut(valid.primitive_atoms, [0,4,8,12,np.inf], labels=['2–4','5–8','9–12','13–24'])
    valid['ops_bin'] = pd.cut(valid.symmetry_operations,[0,8,24,np.inf],labels=['≤8','12–24','48'])
    rates = pd.concat([rate_rows(valid,'atom_bin'), rate_rows(valid,'crystal_system'), rate_rows(valid,'ops_bin')])
    rates.to_csv(HERE/'feature_match_rates.csv', index=False)
    rate_rows(valid,'spacegroup').to_csv(HERE/'spacegroup_match_rates.csv', index=False)
    level_rates=[]
    for level in LEVELS:
        frame=rate_rows(valid[valid.level.eq(level)],'atom_bin');frame['level']=level;level_rates.append(frame)
    pd.concat(level_rates).to_csv(HERE/'atom_rates_within_level.csv', index=False)
    candidate_stats=[]
    for stage in ['generation','relax']:
        for match in ['True','False']:
            group=c[c.stage.eq(stage)&c.is_match.eq(match)]
            for field in ['n_atoms','spacegroup_001','spacegroup_010','inequivalent_sites']:
                vals=group[field].dropna()
                candidate_stats.append(dict(stage=stage, is_match=match, feature=field, n=len(vals), total=len(group),
                                            median=vals.median(), q1=vals.quantile(.25), q3=vals.quantile(.75),
                                            p1_pct=100*vals.eq(1).mean() if field.startswith('spacegroup') else np.nan))
    pd.DataFrame(candidate_stats).to_csv(HERE/'candidate_summary.csv', index=False)
    # Per formula, compare symmetry of its matched candidates to its own unmatched candidates.
    pairs=[]
    for (level,formula,stage),group in c.groupby(['level','formula','stage']):
        for field in ['n_atoms','inequivalent_sites']:
            hit=group.loc[group.is_match.eq('True'),field].dropna()
            miss=group.loc[group.is_match.eq('False'),field].dropna()
            if len(hit) and len(miss):
                pairs.append(dict(level=level,formula=formula,stage=stage,feature=field,
                                  hit_median=hit.median(),miss_median=miss.median(),difference=hit.median()-miss.median()))
    pd.DataFrame(pairs).to_csv(HERE/'within_formula_candidate_comparison.csv',index=False)
    sensitivity=dict(reference_primitive_count_changed=int(valid.primitive_atoms.ne(valid.primitive_atoms_symprec010).sum()),
                     reference_spacegroup_changed=int(valid.spacegroup.ne(valid.spacegroup_symprec010).sum()),
                     reference_feature_errors=int(f.feature_status.ne('evaluated').sum()),
                     candidate_sg_changed=int(c.spacegroup_001.ne(c.spacegroup_010).sum()),
                     candidate_sg_both_known=int((c.spacegroup_001.notna()&c.spacegroup_010.notna()).sum()))
    (HERE/'symmetry_sensitivity.json').write_text(json.dumps(sensitivity,indent=2))
    return rates, stats


def style():
    plt.rcParams.update({'font.family':'serif', 'font.serif':['Nimbus Roman','DejaVu Serif'],
                         'font.size':11, 'axes.spines.top':False, 'axes.spines.right':False,
                         'axes.labelcolor':'#334155', 'text.color':'#1E293B', 'axes.edgecolor':'#94A3B8',
                         'figure.facecolor':'white', 'savefig.facecolor':'white', 'pdf.fonttype':42})


def save(fig, name):
    fig.savefig(HERE/'figures'/f'{name}.png', dpi=220, bbox_inches='tight')
    fig.savefig(HERE/'figures'/f'{name}.pdf', bbox_inches='tight')
    plt.close(fig)


def box(ax, groups, labels, colors, ylabel):
    items=ax.boxplot(groups, tick_labels=labels, patch_artist=True, widths=.5,
                     medianprops={'color':'#1E293B','linewidth':1.6}, flierprops={'marker':'.','markersize':3})
    for patch, color in zip(items['boxes'],colors):
        patch.set_facecolor(color);patch.set_alpha(.25)
    ax.set_ylabel(ylabel)
    ax.grid(axis='y',alpha=.15)


def draw(f,c,rates,stats):
    style();(HERE/'figures').mkdir(exist_ok=True)
    fig,axes=plt.subplots(1,3,figsize=(11.5,3.3),layout='constrained')
    for ax,feature,label in zip(axes,['primitive_atoms','inequivalent_sites','elements'],
                                ['MP primitive-cell atoms','MP inequivalent sites','Number of elements']):
        box(ax,[f.loc[f.level.eq(l),feature].dropna() for l in LEVELS],
            [f'{l}\nn={sum(f.level.eq(l))}' for l in LEVELS],COLORS,label)
    save(fig,'01_level_complexity')
    fig,axes=plt.subplots(1,2,figsize=(11.5,3.6),gridspec_kw={'width_ratios':[1.45,1]},layout='constrained')
    atom=rates[rates.feature.eq('atom_bin')]
    for i,(stage,color,label) in enumerate([('generation','#64748B','Generation'),('relax','#2563EB','Converged relaxation')]):
        g=atom[atom.stage.eq(stage)];x=np.arange(len(g))+(i-.5)*.18
        axes[0].errorbar(x,g.rate_pct,yerr=[g.rate_pct-g.ci_low,g.ci_high-g.rate_pct],
                         marker='o',capsize=4,color=color,label=label)
        for xx,(_,row) in zip(x,g.iterrows()):
            axes[0].annotate(f'{int(row.successful)}/{int(row.known_n)}',(xx,row.rate_pct),
                             xytext=(0,9 if i else -16),textcoords='offset points',ha='center',fontsize=9)
    axes[0].set(xticks=np.arange(4),xticklabels=['2–4','5–8','9–12','13–24'],xlabel='MP primitive-cell atoms',
                ylabel='Successful formulas (%)',ylim=(-8,110));axes[0].legend(fontsize=10);axes[0].grid(axis='y',alpha=.15)
    a=stats[stats.stage.eq('relax')].set_index('feature').loc[FEATURES]
    y=np.arange(len(a))
    axes[1].barh(y-.15,a.pooled_spearman,height=.27,color='#94A3B8',label='Pooled')
    axes[1].barh(y+.15,a.within_level_rank_correlation,height=.27,color='#2563EB',label='Within level')
    axes[1].set(yticks=y,yticklabels=['Atoms','Elements','Inequivalent sites','Point-group ops','Custom score'],
                xlabel='Rank correlation with relaxation success',xlim=(-.9,.5))
    axes[1].axvline(0,color='#94A3B8',lw=.8)
    axes[1].legend(fontsize=9,loc='lower left',bbox_to_anchor=(0,1.01),ncol=2,frameon=False)
    save(fig,'02_atoms_and_associations')
    fig,axes=plt.subplots(1,2,figsize=(11.5,3.5),gridspec_kw={'width_ratios':[1.6,1]},layout='constrained')
    systems=['cubic','hexagonal','trigonal','tetragonal','orthorhombic','monoclinic','triclinic']
    for i,(stage,color,label) in enumerate([('generation','#94A3B8','Generation'),('relax','#2563EB','Converged relaxation')]):
        g=rates[(rates.feature.eq('crystal_system'))&rates.stage.eq(stage)].set_index('category').reindex(systems)
        x=np.arange(len(g))+(i-.5)*.35
        axes[0].bar(x,g.rate_pct,width=.34,color=color,label=label)
        for xx,(_,row) in zip(x,g.iterrows()):
            axes[0].text(xx,row.rate_pct+1.5,f'{int(row.successful)}/{int(row.known_n)}',ha='center',fontsize=8,rotation=0)
    axes[0].set(xticks=np.arange(7),xticklabels=['Cubic','Hexag.','Trig.','Tetrag.','Ortho.','Monocl.','Tricl.'],
                ylabel='Successful formulas (%)',ylim=(0,105));axes[0].tick_params(axis='x',labelsize=9)
    axes[0].legend(fontsize=9);axes[0].grid(axis='y',alpha=.15)
    labels=[]
    for stage in ['generation','relax']:
        for match in ['True','False']:
            group=c[c.stage.eq(stage)&c.is_match.eq(match)]
            labels.append(('Gen.' if stage=='generation' else 'Relax')+'\n'+('Hit' if match=='True' else 'Miss')+f'\nn={len(group):,}')
    for index,(field,color,tolerance) in enumerate([('spacegroup_001','#2563EB','0.01 Å'),
                                                   ('spacegroup_010','#94A3B8','0.10 Å')]):
        vals=[]
        for stage in ['generation','relax']:
            for match in ['True','False']:
                group=c[c.stage.eq(stage)&c.is_match.eq(match)]
                vals.append(100*group[field].eq(1).sum()/group[field].notna().sum())
        x=np.arange(4)+(index-.5)*.36
        axes[1].bar(x,vals,color=color,width=.35,label=tolerance)
        for xx,v in zip(x,vals):axes[1].text(xx,v+.6,f'{v:.1f}',ha='center',fontsize=8)
    axes[1].set(xticks=np.arange(4),xticklabels=labels,ylabel='Candidate structures assigned P1 (%)',ylim=(0,40))
    axes[1].legend(title='symprec',fontsize=9,title_fontsize=9,ncol=2)
    axes[1].tick_params(axis='x',labelsize=9);axes[1].grid(axis='y',alpha=.15)
    save(fig,'03_symmetry')
    fig,axes=plt.subplots(1,3,figsize=(11.5,3.3),layout='constrained')
    groups=['Direct','New after relax','Unmatched'];labels=[f'Direct\nn=35',f'New relax\nn=40',f'Unmatched\nn=102']
    for ax,feature,label in zip(axes,['primitive_atoms','inequivalent_sites','symmetry_operations'],
                                ['MP primitive-cell atoms','MP inequivalent sites','MP point-group operations']):
        box(ax,[f.loc[f.outcome_group.eq(g),feature].dropna() for g in groups],labels,
            ['#0D9488','#2563EB','#94A3B8'],label)
    save(fig,'04_relaxation_groups')


def main():
    f,c=analyze()
    rates,stats=statistics(f,c)
    draw(f,c,rates,stats)
    manifest=dict(match_data=str(DATA), formula_total=len(f), candidate_stage_rows=len(c),
                  reused_geometry_only=str(CACHE), historical_match_labels_used=False,
                  formulas_by_group=f.outcome_group.value_counts().to_dict(),
                  reference_symprec_A=.01, reference_sensitivity_symprec_A=.1, angle_tolerance_degrees=5,
                  candidate_features='cached full populations, joined by level/formula/candidate/stage/path',
                  source_sha256=HASHES, issue_count=len(ISSUES),
                  source_candidate_files_rehashed=False,
                  limitations='Cached candidate geometries are not rehashed individually; no matching rerun. '
                              'Associations observational; candidates clustered by formula; unknown excluded from feature rates.')
    (HERE/'analysis_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(stats.to_string(index=False))
    print(rates.to_string(index=False))


if __name__=='__main__':
    main()
