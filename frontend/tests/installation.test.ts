import assert from 'node:assert/strict'
import test from 'node:test'
import { generatorPaths, installationDefaults, pathExamples } from '../src/components/installation.ts'

test('TCSP examples follow a custom root without adding optional keys to the installation handoff', () => {
  const dirs = { ...installationDefaults, sources: '/scratch/my data//' }
  const paths = generatorPaths(dirs, 'tcsp', 'formula')
  assert.deepEqual(paths, { resource_root: '/scratch/my data/TCSP' })
  const edited = Object.freeze({ resource_root: '~/team data///', database: '~/custom.csv' })
  assert.deepEqual(pathExamples(dirs, 'tcsp', 'formula', edited), {
    resource_root: '~/packages/TCSP',
    database: '~/team data/data/data.csv',
    template_dir: '~/team data/data/mixed_data4',
    embeddings: '~/team data/data/matscholar-embedding.json',
    model_dir: '~/team data/BERTOS/trained_models/ICSD_CN',
    tokenizer_dir: '~/team data/BERTOS/tokenizer',
  })
  assert.equal(pathExamples(dirs, 'tcsp', 'formula', {}).database, '~/packages/TCSP/data/data.csv')
})

test('generator paths and weight examples agree for all modes without changing entered values', () => {
  const dirs = { ...installationDefaults, weights: '~/models here/' }
  const manual = Object.freeze({ environment: '/site/env/', model_dir: '/site/custom', environment_file: '/site/versions.json' })
  for (const [kind, mode, weights] of [
    ['mattergen', 'chemical_system', 'chemical_system'],
    ['mattergen', 'unconditional', 'mattergen_base'],
    ['crystalflow', 'formula', 'ckpt-v1.0.0/CSP-mp-20'],
    ['crystalflow', 'unconditional', 'ckpt-v1.0.0/DNG-mp-20'],
  ]) {
    const paths = generatorPaths(dirs, kind, mode)
    assert.deepEqual(paths, {
      environment: '~/matcsg-envs/' + kind, source_root: '~/packages/' + kind,
      model_dir: '~/models here/' + weights, environment_file: '~/matcsg-envs/' + kind + '/inventory.json',
    })
    assert.deepEqual(pathExamples(dirs, kind, mode, manual), paths)
    const absolute = { ...dirs, sources: '/site/code', weights: '/site/models', [kind]: '/site/env' }
    for (const value of Object.values(pathExamples(absolute, kind, mode, manual))) assert.match(value, /^~\//)
    assert.ok(Object.values(generatorPaths(absolute, kind, mode)).every(path => path.startsWith('/site/')))
  }
})

test('relaxation example never becomes a generator path', () => {
  assert.deepEqual(pathExamples(installationDefaults, 'model', 'ase', {}), { model: '~/models/MACE.model' })
  assert.deepEqual(generatorPaths(installationDefaults, 'model', 'ase'), {})
})
