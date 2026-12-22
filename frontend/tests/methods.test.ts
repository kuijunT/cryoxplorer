import assert from 'node:assert/strict'
import test from 'node:test'
import type { Experiment, GeneratorInfo, Settings } from '../src/api/types.ts'
import {
  categories, cellPreview, controls, keyOf, methodKey, methodTitle, methods,
  orderedFields, parameterDefaults, restoredParameters, restoreStep, runMethod, templateMethod,
} from '../src/components/methods.ts'

test('all nine methods resolve uniquely across templates, history and both locales', () => {
  assert.equal(Object.keys(categories).length, 4)
  assert.equal(new Set(methods.map(keyOf)).size, 9)
  for (const method of methods) {
    const key = keyOf(method)
    const generation = { name: method.name, mode: method.mode, parameters: {} }
    assert.equal(methodKey(method.name, method.mode), key)
    assert.equal(templateMethod({ generation } as Settings), key)
    assert.equal(runMethod({ generator: method.name, generation_mode: method.mode } as Experiment), key)
    assert.equal(runMethod({ generator: method.name, settings: { generation } } as Experiment), key)
    if (key === 'airss.formula') assert.deepEqual(method.pins, ['NFORM', 'SYMMOPS', 'MINSEP', 'VARVOL'])
    else assert.ok(method.pins.length <= 3)
    for (const title of methodTitle(key)) {
      if (method.mode === 'property') assert.match(title, new RegExp(method.name, 'i'))
      else assert.doesNotMatch(title, /airss|pyxtal|tcsp|mattergen|crystalflow/i)
    }
  }
})

test('legacy templates only infer a method from reliable evidence', () => {
  const profiles = [
    { name: 'known', generator: 'crystalflow', mode: 'unconditional' },
    { name: 'unknown', generator: 'mattergen' },
    { name: 'database', generator: 'tcsp' },
  ]
  const infer = (settings: Partial<Settings>) => templateMethod(settings as Settings, profiles)
  assert.equal(infer({ profile: 'known' }), 'crystalflow.unconditional')
  assert.equal(infer({ profile: 'unknown' }), 'unknown')
  assert.equal(infer({ profile: 'missing' }), 'unknown')
  assert.equal(infer({}), 'unknown')
  assert.equal(infer({ seed: '#NFORM=2' }), 'airss.formula')
  assert.equal(infer({ profile: 'database' }), 'tcsp.formula')
  assert.equal(infer({ replay: 'source' }), 'replay')
  assert.equal(infer({ stage: 'child', replay: 'source' }), 'stage')
  assert.equal(runMethod({ generator: 'mattergen' } as Experiment), 'unknown')
  assert.equal(methodKey('airss', 'unknown'), 'unknown')
})

test('old descriptors cannot advertise controls that the agent never exposed', () => {
  const old = { parameters: { seed: 2718, sampling_batch_size: 2, diffusion_guidance_factor: 2 } } as GeneratorInfo
  assert.deepEqual(parameterDefaults(controls(old, 'unconditional')), { seed:2718, sampling_batch_size:2 })
  assert.equal(controls(old, 'chemical_system').diffusion_guidance_factor.exclusiveMin, 0)
  assert.deepEqual(controls(undefined, 'formula'), {})
  const fields = { formula: { target_space_group: {type: 'integer' as const, optional: true, default: null} } }
  assert.deepEqual(parameterDefaults(controls({...old, fields}, 'formula')), {target_space_group:null})
})

test('resume old and current flows without reusing a submit authorization', () => {
  assert.deepEqual([0,1,2,3,4].map(step => restoreStep({step})), [0,1,1,2,2])
  assert.deepEqual([0,1,2,3].map(step => restoreStep({step,flowVersion:2})), [0,1,2,2])
  assert.equal(restoreStep(), 0)
})

test('cell previews multiply full input counts and avoid guessed non-integer counts', () => {
  assert.deepEqual(cellPreview('NaCl',4), {formula:'Na4Cl4', total:8})
  assert.deepEqual(cellPreview('Na4Cl4',2), {formula:'Na8Cl8', total:16})
  assert.equal(cellPreview('Ba0.5Sr0.5TiO3',2), undefined)
  assert.equal(cellPreview('Si',0), undefined)
})

test('a legacy copy preserves YAML defaults and registration overrides before applying explicit edits', () => {
  const rules = { formula_units: {type:'integer' as const, default:4}, factor: {type:'number' as const, default:1.1} }
  assert.equal(parameterDefaults(rules).formula_units,4)
  assert.equal(restoredParameters('pyxtal.formula',rules,{}).formula_units,1)
  assert.deepEqual(restoredParameters('pyxtal.formula',rules,{factor:1.2},{formula_units:8,factor:1.3}),
    {formula_units:8, factor:1.2})
  assert.deepEqual(orderedFields('pyxtal.formula',['angle_tolerance','formula_units','space_group']),
    ['space_group','formula_units','angle_tolerance'])
  const task = { generation_mode:'unconditional',task_id:'a',conditions:{} }
  const mixed = { generation: { name:'mattergen',mode:'chemical_system',parameters:{},tasks:[task] } } as Settings
  assert.equal(templateMethod(mixed),'unknown')
  assert.equal(runMethod({generator:'mattergen',state:{generation_mode:'unconditional'}} as Experiment), 'mattergen.unconditional')
})
