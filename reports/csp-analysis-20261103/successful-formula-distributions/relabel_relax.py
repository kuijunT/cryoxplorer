"""Relabel only relaxation plots; keep source formula levels and generation figures intact."""
from pathlib import Path
import hashlib
import json
import shutil

import pandas as pd
from analyze_successes import HERE, RELAX_LABELS, plot_distributions


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    destination=HERE/'figures/relax'
    backup=HERE/'archive/relax-original-labels-20261104'
    protected=list((HERE/'figures/generation').glob('*'))+list(HERE.glob('*.csv'))
    before={str(p):digest(p) for p in protected}
    if not (destination/'level_mapping.csv').exists():
        backup.mkdir(parents=True,exist_ok=True)
        for path in destination.glob('*'):
            if path.suffix not in {'.png','.pdf'}:
                continue
            saved=backup/path.name
            if saved.exists():
                assert digest(saved)==digest(path),saved
            else:
                shutil.copy2(path,saved)
    data=pd.read_csv(HERE/'successful_formulas.csv')
    plot_distributions(data,stages=['relax'])
    expected_counts=[42,25,7,1]
    rows=[]
    for (source,label),expected in zip(RELAX_LABELS.items(),expected_counts):
        group=data[data.stage.eq('relax')&data.level.eq(source)]
        assert len(group)==expected
        row=dict(source_level=source,display_level=label,successful_formulas=len(group))
        for suffix in ['png','pdf']:
            path=destination/f'{label}_successful_formula_distributions.{suffix}'
            assert path.is_file()
            row[suffix+'_sha256']=digest(path)
        rows.append(row)
    # Old L3 is replaced by the relabeled L5 plot; old L5/L8 are redundant after backup.
    for level in ['L5','L8']:
        for suffix in ['png','pdf']:
            old=destination/f'{level}_successful_formula_distributions.{suffix}'
            if old.exists():
                assert (backup/old.name).is_file()
                old.unlink()
    assert len(list(destination.glob('*.png')))==len(list(destination.glob('*.pdf')))==4
    for path,expected in before.items():
        assert digest(Path(path))==expected,path
    pd.DataFrame(rows).to_csv(destination/'level_mapping.csv',index=False,encoding='utf-8-sig')
    validation=dict(display_mapping=RELAX_LABELS,figures=rows,source_csv_and_generation_figures_unchanged=True,
                    original_figures_backup=str(backup),protected_files_sha256=before)
    (destination/'relabel_validation.json').write_text(json.dumps(validation,ensure_ascii=False,indent=2)+'\n')
    print(pd.DataFrame(rows)[['source_level','display_level','successful_formulas']].to_string(index=False))


if __name__=='__main__':
    main()
