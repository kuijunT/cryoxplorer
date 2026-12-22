import assert from 'node:assert/strict'
import test from 'node:test'
import { experimentField } from '../src/components/experimentFields.ts'

test('legacy parameter and Slurm errors select a field available in the current method', () => {
  const fields = ['SYMMOPS', 'MINSEP', 'raw-seed', 'profile', 'model', 'partition', 'time_limit', 'cpus_per_task', 'gres']
  assert.equal(experimentField('Invalid AIRSS seed directive SYMMOPS', fields), 'SYMMOPS')
  assert.equal(experimentField('Provide a nonempty UTF-8 AIRSS seed up to 256 KiB', fields), 'raw-seed')
  assert.equal(experimentField('Selected model does not match the registered checkpoint', fields), 'profile')
  assert.equal(experimentField('Select a registered, readable model file', fields), 'model')
  assert.equal(experimentField('Invalid Slurm time_limit', fields), 'time_limit')
  assert.equal(experimentField('Slurm CPU allocation is below the thread budget of 3', fields), 'cpus_per_task')
  assert.equal(experimentField('Set a Slurm GPU allocation for CUDA', fields), 'gres')
  assert.equal(experimentField('自动计算需要指定显卡型号', fields), 'gres')
  assert.equal(experimentField('Invalid Slurm account', fields), undefined)
  assert.equal(experimentField('SSH connection refused', fields), undefined)
})

test('direct, automatic and storage checks do not send users to an inactive field', () => {
  assert.equal(experimentField('A local single GPU run requires workers=1', ['workers', 'cpu_budget']), 'workers')
  assert.equal(experimentField('CPU budget exceeded: 8 required, 4 allowed', ['cpu_budget']), 'cpu_budget')
  assert.equal(experimentField('Storage directory changed', ['storage']), 'storage')
  assert.equal(experimentField('Invalid formula length', ['formulas']), 'formulas')
  assert.equal(experimentField('Invalid formula length', ['task_id']), undefined)
})

test('resource budget errors point to the relevant active control in either language', () => {
  const fields = ['workers', 'cpu_budget', 'gpu_budget', 'omp_num_threads']
  assert.equal(experimentField('OpenMP threads per task must be positive', fields), 'omp_num_threads')
  assert.equal(experimentField('2 个任务 × 4 CPU = 8，当前上限 4。可将并发降至 1。', fields), 'workers')
  assert.equal(experimentField('2 tasks × 4 CPUs = 8, limit 4. Reduce workers to 1.', fields), 'workers')
  assert.equal(experimentField('1 个任务 × 4 CPU = 4，当前上限 2。请核对生成与弛豫线程或调整额度。', fields), 'cpu_budget')
  assert.equal(experimentField('Set the GPU budget to 1.', fields), 'gpu_budget')
})
