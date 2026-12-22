<script setup lang="ts">
import { computed } from 'vue'
import type { Experiment, ResourcePlan } from '../api/types'
import { t } from '../locales'
import { openExperiment, connected } from '../stores/workspace'
import { bytes, duration, stamp, value } from './measurements'

const props = defineProps<{ budget: ResourcePlan; run?: Experiment }>()
const cost = computed(() => props.run?.state?.calibration_cost ?? props.budget.calibration_cost)
const progress = computed(() => new Map(props.run?.state?.tasks.map(row => [row.formula, row.performance])))
const ready = computed(() => props.run?.state?.first_available)
const first = computed(() => props.run?.state?.tasks.find(row => row.performance?.first)?.performance?.first ?? ready.value)
const active = computed(() => props.run?.state?.tasks.reduce((n, row) => n + (row.performance?.active || 0), 0))
const entries = computed(() => (props.budget.systems ?? []).map(system => ({ ...system, perf:progress.value.get(system.formula) })))
const sizes = computed(() => entries.value.flatMap(({formula, perf}) =>
  Object.entries(perf?.by_atoms ?? {}).map(([atoms, sample]) => ({ formula, atoms, ...sample }))))
const mixed = computed(() => entries.value.reduce((n, row) => n + (row.perf?.mixed_attempts || 0), 0))
const cache = computed(() => {
  const counts: Record<string,number> = {}
  for (const row of entries.value) {
    for (const [key, count] of Object.entries(row.perf?.initialization || {})) counts[key] = (counts[key] ?? 0) + count
  }
  return counts
})
function open() {
  if (!ready.value || !props.run) return
  openExperiment(props.run.id, 'viewer', ready.value.id)
}
</script>

<template>
  <section class="automatic-report space" data-test="auto-summary">
    <div class="row">
      <h3>{{t('自动优化','Automatic optimization')}}</h3><span class="grow"></span>
      <span>{{budget.cpu_budget}} CPU · {{budget.gpu_budget || 0}} GPU</span>
    </div>
    <div class="metrics">
      <div><small>{{t('并发进程上限','Peak workers')}}</small><b>{{budget.concurrent}}</b></div>
      <div><small>{{t('搜索分片','Search shards')}}</small><b>{{budget.workers}}</b></div>
      <div v-if="run"><small>{{t('当前运行进程','Active workers')}}</small><b>{{active ?? '—'}}</b></div>
      <div v-else><small>{{t('每进程内存预留','Memory per worker')}}</small><b>{{bytes(budget.memory_per_worker)}}</b></div>
      <div><small>{{t('试算覆盖体系','Calibrated systems')}}</small><b>{{cost?.status ? cost.completed + ' / ' + cost.total : t('已跳过','Skipped')}}</b></div>
    </div>
    <p v-if="cost?.status" class="muted">{{t('独立试算','Calibration')}} · {{duration(cost.elapsed)}} · {{t('排队','Queue')}} {{duration(cost.queue_seconds)}}
      · {{value(cost.allocated_cpu_hours ?? cost.cpu_hours,' core-h',4)}} · {{value(cost.allocated_gpu_hours ?? cost.gpu_hours,' GPU-h',4)}}
      <template v-if="cost.billing_pending"> · {{t('暂估，等待 Slurm 结算','Estimate pending Slurm accounting')}}</template>
      <template v-if="cost.vram_bytes"> · {{t('峰值显存','Peak VRAM')}} {{bytes(cost.vram_bytes)}}</template>
    </p>
    <div v-if="first" class="first">
      <div>
        <b>{{t('首个收敛结构','First converged structure')}} · {{first.task}} #{{first.attempt}} · {{duration(first.seconds)}}</b>
        <small>{{t('计算端提交','Committed')}} {{stamp(Date.parse(first.committed)/1000)}}
          · {{t('本机可查看','Available locally')}} {{ready ? stamp(Date.parse(ready.indexed)/1000) : t('同步中','Syncing')}}</small>
      </div>
      <button v-if="ready" type="button" class="button small" :disabled="!connected" @click="open">{{t('查看结构','View structure')}}</button>
    </div>
    <p v-if="Object.keys(cache).length" class="muted">
      {{t('模型缓存命中 / 转换 / 独立回退','Model hits / builds / isolated')}} {{cache.model_hit||0}} / {{cache.model_built||0}} / {{cache.model_private||0}}
      · {{t('JIT 命中 / 编译','JIT hits / builds')}} {{cache.jit_cached||0}} / {{cache.jit_built||0}}
      · {{t('模型准备','Model setup')}} {{duration(cache.model_seconds)}} · {{t('JIT 累计','Total JIT')}} {{duration(cache.jit_seconds)}}
      <template v-if="cache.jit_wait_seconds >= 0.5"> · {{t('其中等待其他进程','Includes waiting for other workers')}} {{duration(cache.jit_wait_seconds)}}</template>
    </p>
    <p v-if="entries.some(r=>r.perf?.hardware_changed)" class="notice warn">{{t('计算硬件发生变化，相关进程使用单线程。','Hardware changed. Affected workers use one thread.')}}</p>
    <details v-if="entries.length">
      <summary>{{t('各体系资源与批次','Allocation and batches by system')}}</summary>
      <div class="table-scroll limited"><table>
        <thead><tr><th>{{t('体系','System')}}</th><th>{{t('尝试上限','Attempts')}}</th><th>{{t('进程数','Workers')}}</th><th>{{t('每进程线程','Threads per worker')}}</th>
          <template v-if="run"><th>{{t('当前批次大小','Current batch sizes')}}</th><th>{{t('稳态收敛数 / h','Steady converged / h')}}</th><th>{{t('预计剩余','Est. left')}}</th></template>
        </tr></thead>
        <tbody><tr v-for="row in entries" :key="row.formula">
          <td>{{row.formula}}</td><td>{{row.count}}</td><td>{{row.parts}}</td>
          <td>{{row.perf?.threads?.join(' / ') || row.threads}}</td>
          <template v-if="run"><td>{{row.perf?.chunks?.join(' / ') || '—'}}</td>
            <td>{{value(row.perf?.steady_hour, '', 1)}} <small v-if="row.perf?.steady_samples">n={{row.perf.steady_samples}}</small></td>
            <td>{{duration(row.perf?.remaining_s)}}</td></template>
        </tr></tbody>
      </table></div>
      <small>{{t('首批优先尝试 1 个候选。后续每批在 1、2、5、10 中调整。预计剩余时间按最近完整热批次计算，排队另计。','The first worker starts with one attempt. Subsequent batches adapt between 1, 2, 5 and 10. Estimates use recent complete warm batches and exclude queue time.')}}</small>
    </details>
    <details v-if="sizes.length || mixed">
      <summary>{{t('按原子数查看近期耗时','Recent timings by atom count')}}</summary>
      <div v-if="sizes.length" class="table-scroll limited"><table>
        <thead><tr>
          <th>{{t('体系','System')}}</th><th>{{t('原子数','Atoms')}}</th>
          <th>{{t('收敛 / 尝试','Converged / attempted')}}</th><th>{{t('每次尝试平均用时 (s)','Mean seconds per attempt')}}</th>
        </tr></thead>
        <tbody><tr v-for="row in sizes" :key="row.formula + '/' + row.atoms">
          <td>{{row.formula}}</td><td>{{row.atoms}}</td><td>{{row.converged}} / {{row.attempted}}</td>
          <td>{{value(row.worker_seconds / row.attempted, '', 2)}}</td>
        </tr></tbody>
      </table></div>
      <small>{{t('只按原子数相同的完整热批次计算平均用时，含进程启动开销。','Means use complete warm batches of identical size, including process startup.')}}</small>
      <small v-if="mixed">{{t(`有 ${mixed} 次尝试来自混合或未知规模批次，仅计入整体速度。`,`${mixed} attempts from mixed or unknown sizes count toward overall throughput only.`)}}</small>
    </details>
  </section>
</template>

<style scoped>
.automatic-report { border: 1px solid var(--edge); padding: 18px; border-radius: 10px; display: grid; gap: 14px; min-width: 0; font-variant-numeric: tabular-nums }
.automatic-report h3, .automatic-report p { margin: 0 }
.metrics { display:grid; grid-template-columns: repeat(auto-fit, minmax(112px,1fr)); gap: 12px }
.metrics b { display: block; margin-top: 5px; font-size: 19px; color: var(--ink); font-weight: 530 }
.first { background: var(--tint); border-radius: 7px; display:flex; align-items:center; justify-content:space-between; gap: 10px; flex-wrap: wrap; padding: 12px }
.first small { display:block; margin-top: 4px }
details { min-width:0 }
</style>
