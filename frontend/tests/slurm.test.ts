import assert from 'node:assert/strict'
import test from 'node:test'
import type { Environment, SlurmOptions, SlurmPartition, SlurmResources } from '../src/api/types.ts'
import {
  allocationProblem, allowedAccounts, chooseSlurm, defaultAccount, gpuFlag, gpuLabel, gpuRequest, gpuTotal,
  needsManual, nonempty, probeFlags, recommendedPartition,
} from '../src/components/slurm.ts'

const host: Environment = { kind: 'ssh', id: 'a', name: 'test' }
const normal: SlurmPartition = {
  name: 'normal', state: 'up', nodes: 13, gpu_nodes: 3, max_gpus: 1, gpus: { '4080': 1, a4500: 1 }, accounts: ['project'],
}
const gpu: SlurmPartition = {
  name: 'gpu', state: 'up', nodes: 5, gpu_nodes: 5, max_gpus: 8, gpus: { '5090': 8, a5000nvlink: 2 }, accounts: ['lab','project'],
}
const extra: SlurmPartition = { ...gpu, name: 'extra', accounts: ['lab'] }
const site: SlurmResources = {
  partitions: [normal, extra, gpu], accounts: ['lab', 'project'], default_account:'project', default_partition:'normal', warnings:[],
}
const en = (_zh:string, english:string) => english
function problem(values:SlurmOptions, manual = false, automatic = false) {
  return allocationProblem(values, true, automatic, site, manual, en)
}

test('use cluster and account defaults for CPU and a dedicated partition for GPU', () => {
  assert.equal(defaultAccount(site, extra), 'lab')
  assert.deepEqual(allowedAccounts(site, normal), ['project'])
  assert.deepEqual(nonempty(chooseSlurm(host, 'cpu', site)), {partition:'normal', account:'project'})
  assert.deepEqual(nonempty(chooseSlurm(host, 'gpu', site)), {partition:'gpu', account:'project', gres:'gpu:1'})
  const ambiguous = { ...site, partitions:[normal,extra,{...gpu,name:'training'}] }
  assert.equal(recommendedPartition(ambiguous, true), undefined)
  assert.equal(recommendedPartition({...site,partitions:[normal,{...gpu,state:'down'}]},true), normal)
  assert.match(problem(chooseSlurm(host,'gpu',ambiguous)), /Select a GPU partition/)
  assert.match(problem({partition:'gpu',account:'other',gres:'gpu:1'}), /account/)
  assert.equal(problem({partition:'unknown',account:'other',gres:'license:1,gpu:5090:1'},true),'')
  const noGpu = {...site, partitions:[{...normal,gpu_nodes:0,max_gpus:0,gpus:{}}]}
  assert.match(allocationProblem({gres:'gpu:1'},true,false,noGpu,false,en),/No listed partition/)
  assert.equal(allocationProblem({gres:'gpu:1'},true,false,noGpu,true,en),'')
})

test('read the GPU flag without changing site-specific case or losing custom GRES', () => {
  assert.equal(gpuFlag('a5000nvlink', 2), 'gpu:a5000nvlink:2')
  assert.equal(gpuLabel('a5000nvlink'), 'A5000NVLink')
  assert.deepEqual(gpuRequest('gpu:1'), {type:'',count:1})
  assert.equal(gpuTotal('license:1,gpu:a5000:2,gpu:5090:1'), 3)
  assert.equal(gpuRequest('gpu:01'), undefined)
  assert.deepEqual(probeFlags({partition:'cpu'}),{partition:'cpu'})
  assert.equal(needsManual({gres:'gpu:1,license:1'},true),true)
  assert.equal(needsManual({gres:'gpu:1'},true),false)
  assert.equal(needsManual({partition:'first,second'},false),true)
  assert.deepEqual(probeFlags({...chooseSlurm(host,'gpu',site),memory:'16G',cpus_per_task:6,time_limit:'01:00:00'}),
    {partition:'gpu',account:'project',gres:'gpu:1'})
  assert.match(problem({partition:'gpu',gres:'gpu:a5000nvlink:3'}), /model and count/)
  assert.match(problem({partition:'normal',gres:'gpu:5090:1'}), /model and count/)
  assert.match(problem({partition:'gpu',gres:'gpu:1'}, false, true), /specific GPU/)
  assert.equal(problem({partition:'gpu',gres:'gpu:5090:1'}, false, true), '')
  assert.match(problem({partition:'gpu',gres:'gpu:5090:2'}, true, true), /specific GPU/)
  assert.match(allocationProblem({gres:'gpu:1'},false,false,site,true,en), /CPU-only/)
})

test('keep per-device history ahead of defaults and only retain routing keys after a probe', () => {
  const configured: Environment = {
    ...host, defaults:{execution:'slurm',slurm:{partition:'short',cpus_per_task:4},
      gpu_slurm:{partition:'extra',account:'lab',gres:'gpu:5090:2',memory:'8G'}},
    recent_slurm:{gpu:{partition:'gpu',gres:'gpu:1',account:'project'}},
  }
  assert.deepEqual(nonempty(chooseSlurm(configured,'gpu',site)), {partition:'gpu',gres:'gpu:1',account:'project',memory:'8G'})
  assert.deepEqual(nonempty(chooseSlurm(configured,'cpu',site)), {partition:'short',account:'project',cpus_per_task:4})
  const old:Environment = {...host,defaults:{execution:'slurm',slurm:{partition:'extra',account:'lab',gres:'gpu:5090:2',memory:'8G'}}}
  assert.deepEqual(nonempty(chooseSlurm(old,'cpu',site)), {partition:'normal',account:'project',memory:'8G'})
  assert.deepEqual(nonempty(chooseSlurm(old,'gpu',site)), old.defaults?.slurm)
  assert.equal(chooseSlurm(host,'gpu').gres,'gpu:1')
})
