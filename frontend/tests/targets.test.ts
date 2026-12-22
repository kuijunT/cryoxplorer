import test from 'node:test'
import assert from 'node:assert/strict'
import type { ConditionRule, GenerationTask } from '../src/api/types.ts'
import { editTasks, invalidTarget, parseTargets, targetRange, taskRows, validTaskId } from '../src/components/targets.ts'
import { effectiveParameters, integrationSteps } from '../src/components/methods.ts'
import { generatorPaths, installationDefaults, installedModels, officialModels } from '../src/components/installation.ts'

const gap: ConditionRule[] = [{ key: 'dft_band_gap', type: 'number', min: 0, unit: 'eV', example: 2 }]
const joint: ConditionRule[] = [
  { key: 'elements', type: 'elements', example: ['Li','O'] },
  { key: 'energy_above_hull', type: 'number', min: 0, unit: 'eV/atom', example: 0.05 },
]

test('quoted, reordered CSV and spreadsheet paste preserve task pairs without Cartesian expansion', () => {
  const rows = parseTargets('\uFEFFenergy_above_hull,task_id,elements\r\n0.05,li,"Li,O"\r\n2.5e-2,si,Si-O\r\n', joint, true)
  const pasted = parseTargets('li\tLi O\t0.05\nsi\tSi,O\t0.025', joint)
  const expected = [
    {task_id:'li', generation_mode:'property', conditions:{elements:['Li','O'], energy_above_hull:0.05}},
    {task_id:'si', generation_mode:'property', conditions:{elements:['Si','O'], energy_above_hull:0.025}},
  ]
  assert.deepEqual(taskRows(rows,'property'), expected)
  assert.deepEqual(taskRows(pasted,'property'), expected)
  assert.deepEqual(taskRows(editTasks(expected),'property'), expected)
  const single = parseTargets('1\n2\n3\n', gap)
  assert.deepEqual(single.map(row => row.id), ['task-1','task-2','task-3'])
  assert.deepEqual(taskRows(single,'property').map(row => row.conditions.dft_band_gap), [1,2,3])
  assert.deepEqual(parseTargets('dft_band_gap\n1\n2\n3',gap,true),single)
})

test('full cell, negative energy, zero pressure, elements, and unconditioned tasks round trip', () => {
  const cases: GenerationTask[] = [
    { task_id:'a', generation_mode:'formula', conditions:{formula:'Na4Cl4'} },
    { task_id:'a', generation_mode:'property', conditions:{formula:'Si3O6', pressure:0} },
    { task_id:'a', generation_mode:'property', conditions:{formation_energy_per_atom:-2} },
    { task_id:'a', generation_mode:'property', conditions:{dft_mag_density:0.15, hhi_score:1000} },
    { task_id:'a', generation_mode:'chemical_system', conditions:{elements:['Li','O']} },
    { task_id:'a', generation_mode:'unconditional', conditions:{} },
  ]
  for (const row of cases) assert.deepEqual(taskRows(editTasks([row]),row.generation_mode),[row])
})

test('invalid headers, broken pairs, nonfinite values and unsafe identifiers have line numbers', () => {
  for (const csv of ['1\n2', 'dft_band_gap,dft_band_gap\n1,2','task_id,dft_band_gap,other\na,2,1', 'dft_band_gap'])
    assert.throws(() => parseTargets(csv,gap,true), {message:'1'})
  for (const row of ['a,', 'a,-1', 'a,1e900', 'a,NaN', 'a,0x10', 'a,1,2','a,"1"x','a,"1','../bad,1','inputs,2'])
    assert.throws(() => parseTargets('task_id,dft_band_gap\n'+row,gap,true), {message:'2'})
  assert.throws(() => parseTargets('a,2\na,3',gap),{message:'2'})
  for (const csv of ['Li Li,2','Li,', 'Li XxY,2', 'elements,energy_above_hull\nLi,O,2'])
    assert.throws(() => parseTargets(csv,joint))
  assert.throws(() => parseTargets('1\n'.repeat(10001), gap), {message:'10001'})
  for (const id of ['', 'x'.repeat(129), 'run.json','submissions','worker.sbatch','local-execution.json','x/y']) assert.ok(!validTaskId(id))
  assert.ok(validTaskId('cell-1(3)_x.1'))
})

test('a changed model cannot silently consume other targets and bounds include the endpoints', () => {
  const sg: ConditionRule[] = [{ key:'space_group', type:'integer', min:1, max:230, example:225 }]
  const modulus: ConditionRule[] = [{ key:'ml_bulk_modulus', type:'number', exclusiveMin:0, example:200 }]
  assert.equal(targetRange(sg[0]),'≥ 1 · ≤ 230')
  assert.equal(targetRange(modulus[0]),'> 0')
  assert.equal(invalidTarget(parseTargets('1',gap)[0],sg),'model')
  assert.equal(invalidTarget({id:'a', text:'', values:{elements:'Li O'}},joint),'energy_above_hull')
  assert.throws(() => parseTargets('0',modulus))
  for (const n of ['0','1.5','231']) assert.throws(() => parseTargets(n,sg))
  assert.equal(parseTargets('1\n230',sg).length,2)
})

test('active alternatives are exclusive without clearing editor state, including half-even rounding', () => {
  assert.equal(integrationSteps(0.4),2)
  assert.equal(integrationSteps(1/3.5),4)
  assert.equal(integrationSteps(0.01),100)
  const source = Object.freeze({ode_steps:100,step_lr:0.025})
  assert.deepEqual(effectiveParameters(source),{step_lr:0.025})
  assert.deepEqual(effectiveParameters({...source,step_lr:null}),{ode_steps:100,step_lr:null})
  const lattice = {a:5,b:5,c:5,alpha:90,beta:90,gamma:90}
  assert.deepEqual(effectiveParameters({lattice,factor:1.1,sites:null}),{lattice,sites:null})
})

test('installation and registration agree on all official checkpoints and a custom selection', () => {
  for (const [name, modes] of Object.entries(officialModels)) {
    assert.equal(new Set(Object.values(modes).flat()).size,name==='mattergen'?9:4)
    for (const [mode, models] of Object.entries(modes)) {
      for (const id of models) {
        const dir = generatorPaths(installationDefaults,name,mode,id).model_dir
        assert.equal(dir, (name==='mattergen'?'~/models/':'~/models/ckpt-v1.0.0/')+id)
      }
    }
  }
  const dirs = {...installationDefaults, mattergen_models:['ml_bulk_modulus']}
  assert.deepEqual(installedModels(dirs,'mattergen','property'),['ml_bulk_modulus'])
  assert.deepEqual(installedModels(dirs,'mattergen','unconditional'),[])
  assert.throws(() => generatorPaths(dirs,'mattergen','property','chemical_system'))
})
