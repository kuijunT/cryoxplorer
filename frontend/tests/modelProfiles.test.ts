import test from 'node:test'
import assert from 'node:assert/strict'
import type { Profile, Settings } from '../src/api/types.ts'
import { generatorPaths, installationDefaults, officialModels, pathExamples, profileName, uniqueEnvironment } from '../src/components/installation.ts'
import { modelTitle, namedProfile, preferredProfile, defaultModel } from '../src/components/modelProfiles.ts'
import { templateMethod } from '../src/components/methods.ts'

test('one shared path set per generator and home-relative help for all 13 models', () => {
  const ids = new Set<string>()
  for (const kind of ['mattergen', 'crystalflow']) {
    const custom = { ...installationDefaults, sources: '/site/code', [kind]: '/site/python', model_roots: { [kind]: '/site/checkpoints' } }
    const paths = generatorPaths(custom, kind, 'shared')
    assert.deepEqual(paths, {
      environment: '/site/python', source_root: '/site/code/' + kind,
      environment_file: '/site/python/inventory.json', model_root: '/site/checkpoints',
    })
    const help = pathExamples(custom, kind, 'shared', paths)
    const folder = kind === 'mattergen' ? 'checkpoints' : 'ckpt-v1.0.0'
    assert.equal(help.model_root, '~/packages/' + kind + '/' + folder)
    assert.ok(Object.values(help).every(value => value.startsWith('~/')))
    assert.equal(pathExamples(installationDefaults, kind, 'shared', {source_root:'~/custom/'}).model_root, '~/custom/' + folder)
    const projects = { [kind]: '/site/custom-project' }
    assert.equal(generatorPaths({...installationDefaults, projects}, kind, 'shared').model_root, '/site/custom-project/' + folder)
    assert.ok(Object.values(pathExamples({...custom, projects}, kind, 'shared', paths)).every(value => value.startsWith('~/')))
    for (const [mode, models] of Object.entries(officialModels[kind])) {
      for (const model of models) {
        assert.equal(generatorPaths(custom, kind, mode, model).model_dir, '/site/checkpoints/' + model)
        assert.ok(modelTitle(model).every(title => title !== model))
        ids.add(model)
      }
    }
  }
  assert.equal(ids.size, 13)
})

test('environment and profile suggestions never choose between ambiguous matches', () => {
  assert.equal(profileName('MatterGen', ['Mattergen-01','MatterGen-03']), 'MatterGen-02')
  assert.equal(uniqueEnvironment('mattergen', ['~/env/MatterGen','~/env/crystalflow'], []), '~/env/MatterGen')
  assert.equal(uniqueEnvironment('mattergen', ['~/env/mattergen','~/alt/mattergen'], []), '')
  assert.equal(uniqueEnvironment('crystalflow', [], ['~/A','~/A']), '~/A')
  assert.equal(uniqueEnvironment('crystalflow', ['~/env/crystalflow'], ['~/A','~/B']), '')
})

test('unconditional defaults and choices follow available models and the selected shared name', () => {
  const ids = ['mp_20_base', 'mattergen_base']
  const rows: Profile[] = ids.flatMap(model_id => ['A', 'B'].map(shared_name => ({
    generator: 'mattergen', mode: 'unconditional', kind: 'task', name: shared_name + '(' + model_id + ')',
    shared_name, model_id, available: true, tasks: [], parameters: {},
  })))
  assert.equal(defaultModel(ids, rows), 'mattergen_base')
  assert.equal(defaultModel(ids, []), 'mattergen_base')
  const same = rows.filter(row => row.model_id === 'mp_20_base')
  assert.equal(preferredProfile(same, 'B')?.name, 'B(mp_20_base)')
  same[1].available = false
  assert.equal(preferredProfile(same, 'B')?.name, 'A(mp_20_base)')
  assert.equal(defaultModel(ids, same), 'mp_20_base')
  assert.equal(preferredProfile([]), undefined)
  rows[0].aliases = ['old', 'old-copy']
  for (const name of [...rows[0].aliases, rows[0].name]) {
    assert.equal(namedProfile(rows, name), rows[0])
    assert.equal(templateMethod({ profile: name } as Settings, rows), 'mattergen.unconditional')
  }
  assert.equal(namedProfile(rows, 'old-extra'), undefined)
})
