"""Copy the current worktree and Git history; leave all production paths untouched."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess

source = Path('/home/taokuijun/airss-benchmark')
target = Path('/home/taokuijun/cryoxplorer')
report = source / 'reports/fixes/project-rename-cryoxplorer-20261111'
if target.exists() and not (target / '.git').is_dir():
    raise FileExistsError(f'Refusing to overwrite unrelated {target}')
tracked = subprocess.check_output(['git', '-C', str(source), 'ls-files', '-z']).split(b'\0')
untracked = subprocess.check_output(['git', '-C', str(source), 'ls-files', '--others', '--exclude-standard', '-z']).split(b'\0')
selected = {p.decode() for p in tracked if p}
excluded = []
for raw in untracked:
    if not raw:
        continue
    name = raw.decode()
    if name.startswith(('data/', 'reports/', 'runs/', 'tests/runs/', '.codex/', '.agents/', '.aws/')):
        excluded.append(name)
    else:
        selected.add(name)
# Fixtures required by existing integration tests and the default offline model/dataset.
for prefix in ['reports/modulu_spilit/baselines', 'data/model', 'data/benchmark/CSPbenchmark']:
    selected.update(str(p.relative_to(source)) for p in (source / prefix).rglob('*') if p.is_file())
selected = {p for p in selected if not p.startswith(('runs/', 'tests/runs/'))}
if not target.exists():
    target.mkdir()
    # Independent Git objects/index, no hardlinks to the source.
    shutil.copytree(source / '.git', target / '.git')
assert subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD']) == subprocess.check_output(
    ['git', '-C', str(target), 'rev-parse', 'HEAD'])
manifest = []
for name in sorted(selected):
    old, new = source / name, target / name
    if not old.exists():
        manifest.append({'path': name, 'state': 'deleted_in_source'})
        continue
    if old.is_symlink() and not name.startswith('reports/modulu_spilit/baselines/'):
        raise ValueError(f'Source symlink needs explicit review: {old}')
    new.parent.mkdir(parents=True, exist_ok=True)
    before = hashlib.sha256(old.read_bytes()).hexdigest()
    if new.exists():
        if hashlib.sha256(new.read_bytes()).hexdigest() != before:
            raise ValueError(f'Refusing to overwrite a different file: {new}')
    else:
        shutil.copy2(old, new)
    after = hashlib.sha256(new.read_bytes()).hexdigest()
    if before != after or hashlib.sha256(old.read_bytes()).hexdigest() != before:
        raise ValueError(f'Changed during copy: {name}')
    manifest.append({'path': name, 'sha256': before, 'size': old.stat().st_size})
result = {'source': str(source), 'target': str(target), 'files': manifest,
          'excluded_untracked_archive_files': excluded,
          'old_head': subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip(),
          'new_head': subprocess.check_output(['git', '-C', str(target), 'rev-parse', 'HEAD'], text=True).strip()}
assert result['old_head'] == result['new_head']
(report / 'copy-manifest.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'copied_files': len(manifest), 'archived_untracked_files_retained_at_source': len(excluded),
                  'git_head': result['new_head'], 'target': str(target)}))
