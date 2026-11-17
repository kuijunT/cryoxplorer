import ast
import hashlib
import json
from pathlib import Path
import re
import yaml

root = Path('/tmp/cryox-mattergen-source-20261116')
modules = {}
for p in (root/'mattergen').rglob('*.py'):
    name = '.'.join(p.relative_to(root).with_suffix('').parts)
    if name.endswith('.__init__'):
        name = name[:-9]
    modules[name] = p

def targets(value):
    if isinstance(value, dict):
        for k,v in value.items():
            if k == '_target_' and isinstance(v, str):
                yield v
            else:
                yield from targets(v)
    elif isinstance(value, list):
        for v in value:
            yield from targets(v)

def module_for(name):
    while name:
        if name in modules:
            return name
        name = name.rpartition('.')[0]

configs = {}
for name in ['checkpoints/mattergen_base/config.yaml','checkpoints/chemical_system/config.yaml',
             'mattergen/sampling_conf/default.yaml','mattergen/sampling_conf/csp.yaml']:
    data = yaml.safe_load((root/name).read_text())
    if name.startswith('checkpoints/'):
        data = data['lightning_module']  # only this subtree is actually instantiated by inference
    configs[name] = list(targets(data))
queue = ['mattergen.generator']
for values in configs.values():
    queue += [module_for(v) for v in values if v.startswith('mattergen.')]
seen=set(); external=set()
while queue:
    module=queue.pop()
    if not module or module in seen:
        continue
    seen.add(module)
    p=modules[module]
    package = module if p.name == '__init__.py' else module.rpartition('.')[0]
    node=ast.parse(p.read_text())
    imports=[]
    for part in ast.walk(node):
        if isinstance(part, ast.Import):
            imports.extend(a.name for a in part.names)
        elif isinstance(part, ast.ImportFrom):
            prefix=part.module or ''
            if part.level:
                base=package.split('.')
                prefix='.'.join(base[:len(base)-part.level+1]+([prefix] if prefix else []))
            imports.append(prefix)
            imports.extend(prefix+'.'+a.name for a in part.names)
    for dep in imports:
        if dep.startswith('mattergen'):
            dest=module_for(dep)
            if dest:
                queue.append(dest)
        elif dep:
            external.add(dep.split('.')[0])
    parent=module.rpartition('.')[0]
    if parent in modules:
        queue.append(parent)
rows=[]
for m in sorted(seen):
    path=modules[m]
    raw=path.read_bytes()
    rows.append({'path':str(path.relative_to(root)), 'lines':len(raw.splitlines()),
                 'sha256':hashlib.sha256(raw).hexdigest()})
result={'method':'Conservative AST import closure plus Hydra targets from instantiated lightning_module subtree and sampling configs. Includes imports inside functions/branches; not a proven minimal runtime slice.',
        'commit':'92423660a8bd70e83679086e88f88596d484dc16','configs':configs,
        'python_files':rows,'file_count':len(rows),'total_lines':sum(r['lines'] for r in rows),
        'import_roots':sorted(external)}
Path('/tmp/mattergen-static-inventory.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({k:v for k,v in result.items() if k not in ('python_files','configs')},indent=2))
print('\n'.join(r['path'] for r in rows))
