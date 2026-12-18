import assert from 'node:assert/strict'
import test from 'node:test'
import type { NodeSnapshot, Plan, Settings } from '../src/api/types.ts'
import { cpuLimit, estimateResources, resourceProblem, suggestedWorkers } from '../src/components/resourcePlan.ts'

const fields = { count: 1000, workers: 4, chunk: 1, omp: 1, mkl: 1, timeout: 600, total: '' as const, cap: '' as const }
const settings: Settings = { name: 'Si', options: { num_structures: 1000 }, workers: 4, relaxation: { device: 'cpu' } }
const en = (_zh: string, text: string) => text

test('workers apply to unique tasks, independent of attempts and chunk size', () => {
  const one = estimateResources(fields, settings, 1, 32)
  assert.equal(one.demand, 1)
  assert.equal(one.attempts, 1000)
  assert.equal(one.seconds, 600)
  const four = estimateResources(fields, settings, 4, 32)
  assert.equal(four.attempts, 4000)
  assert.equal(four.demand, 4)
  assert.equal(suggestedWorkers(four, false), 1)
  const batch = estimateResources({ ...fields, chunk: 10, count: 1003 }, settings, 1, 32)
  assert.equal(batch.seconds, 6000)
  assert.equal(batch.tailSeconds, 1800)
  assert.equal(batch.demand, 1)
  const capped = estimateResources({ ...fields, chunk: 10, count: 3, total: 9.5 }, settings, 1, 32)
  assert.equal(capped.batch, 3)
  assert.equal(capped.seconds, 9.5)
})

test('budget respects visible CPUs, quotas, user limit and both thread pools', () => {
  assert.equal(cpuLimit(32, { cores: 18, cpu_limit: 16.9 } as NodeSnapshot), 16)
  const request = { ...fields, workers: 8, omp: 2, mkl: 4, cap: 32 }
  const ok = estimateResources(request, settings, 8, 32)
  assert.equal(ok.demand, 32)
  assert.equal(suggestedWorkers(ok, true), 8)
  assert.equal(resourceProblem(request, settings, ok, en), '')
  const low = estimateResources({ ...request, cap: 16 }, settings, 8, 32)
  assert.equal(suggestedWorkers(low, true), 4)
  assert.match(resourceProblem(request, settings, low, en), /32.*16.*4.*2/)
  assert.equal(suggestedWorkers(estimateResources(request, settings, 8, 3), true), 0)
})

test('CUDA checks configured workers and Slurm sums per-task GPU and CPU requests', () => {
  const cuda = { ...settings, relaxation: { device: 'cuda:0' } }
  assert.match(resourceProblem(fields, cuda, estimateResources(fields, cuda, 1, 32), en), /1 worker/)
  const pair = { ...fields, workers: 2, omp: 3 }
  const queued = { ...cuda, slurm: { cpus_per_task: 4, gres: 'gpu:a100:1' } }
  const view = estimateResources(pair, queued, 4, 1)
  assert.equal(view.demand, 8)
  assert.equal(view.gpuTotal, 2)
  assert.equal(view.limit, null)
  assert.equal(resourceProblem(pair, queued, view, en), '')
  for (const gres of ['', 'gpu:0', 'gpu:1,gpu:0', 'gpu:1.5', 'gpu:a:']) {
    const invalid = { ...cuda, slurm: { gres } }
    assert.match(resourceProblem(pair, invalid, estimateResources(pair, invalid, 4, 1), en), /GPU/)
  }
})

test('only checked profiles and replay inputs determine actual budgets', () => {
  const profile = { ...settings, profile: 'flow' }
  const pending = estimateResources(fields, profile, null, 64)
  for (const key of ['tasks', 'attempts', 'threads', 'cuda', 'demand', 'seconds'] as const) assert.equal(pending[key], null)
  const plan = { systems: ['A','B'], generator: 'crystalflow', attempts: 12,
    resources: { uses_cuda: true, threads: 5, generation_device: 'cuda' } } as Plan
  const checked = estimateResources(fields, profile, null, 64, plan)
  assert.equal(checked.demand, 10)
  assert.equal(checked.generator, 'cuda')
  assert.equal(checked.seconds, null)
  const replay = { ...settings, replay: 'source' }
  assert.equal(estimateResources(fields, replay, 2, 16).attempts, null)
  const frozen = estimateResources({ ...fields, chunk: 8 }, replay, 2, 16,
    { ...plan, attempts: 3, resources: { threads: 1, uses_cuda: false, max_chunk: 2 } })
  assert.equal(frozen.attempts, 3)
  assert.equal(frozen.batch, 2)
  assert.equal(frozen.seconds, null)
})

test('empty total time is allowed but zero, infinities and fractional counts are not', () => {
  const view = estimateResources(fields, settings, 4, 8)
  for (const change of [{ timeout: 0 }, { timeout: Infinity }, { total: NaN }, { total: 0 }, { chunk: 1.5 },
    { workers: 0 }, { omp: -1 }, { mkl: 0 }, { cap: 0 }]) {
    assert.ok(resourceProblem({ ...fields, ...change }, settings, view, en))
  }
})
