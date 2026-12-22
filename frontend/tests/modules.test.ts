import assert from 'node:assert/strict'
import test from 'node:test'
import type { Experiment, Group } from '../src/api/types.ts'
import { compositionGroups, formulaText, groupKey } from '../src/components/compositions.ts'
import { moduleOf, modules } from '../src/modules.ts'

test('only available modules supply navigation, settings and detail tabs', () => {
  assert.deepEqual(modules.map(m => m.id), ['structure'])
  const legacy = {} as Experiment
  const module = moduleOf(legacy)
  assert.equal(module?.environment, 'structure')
  assert.equal(module?.list, 'structure')
  assert.equal(module?.templates, 'templates')
  assert.deepEqual(module?.tabs, ['overview','analysis','viewer','usage','logs','files'])
  assert.equal(moduleOf({ module:'unknown' } as Experiment), undefined)
})

function group(task: string, composition: string, attempted: number) {
  return {task, composition, attempted} as Group
}

test('task IDs scope repeated formula labels and failures never lead the count sort', () => {
  const groups = [
    group('first', 'FeO', 10), group('first', 'Fe2O3', 20),
    group('second', 'Fe2O3', 99), group('first', 'unclassified', 900),
  ]
  const sorted = compositionGroups(groups,'first','','count')
  assert.deepEqual(sorted.map(groupKey), ['first/Fe2O3', 'first/FeO', 'first/unclassified'])
  assert.notEqual(groupKey(groups[1]), groupKey(groups[2]))
  assert.equal(groups[0].composition, 'FeO')
  assert.deepEqual(compositionGroups(groups,'second',' Fe₂O₃ ','formula'), [groups[2]])
  assert.deepEqual(compositionGroups(groups,null,'Fe2O3','count'), [groups[2],groups[1]])
})

test('ordinary searches expose the original formula as well as the reduced formula', () => {
  const groups = [group('Li4O2', 'Li2O', 34), group('NaCl', 'NaCl', 20)]
  assert.equal(formulaText('Li12Fe(PO4)2'), 'Li₁₂Fe(PO₄)₂')
  assert.deepEqual(compositionGroups(groups,null,'Li₄','formula'), [groups[0]])
  assert.deepEqual(compositionGroups(groups,null,'li2o','formula'), [groups[0]])
})
