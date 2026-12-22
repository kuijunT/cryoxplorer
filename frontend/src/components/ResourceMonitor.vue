<script setup lang="ts">
import { position } from '../stores/position'
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { api, exportUsage, query } from '../api'
import type { Experiment, UsagePoint, UsageReport, UsageSummary } from '../api/types'
import { num, t } from '../locales'
import { active, connected, desktopSsh, report } from '../stores/workspace'
import Badge from './Badge.vue'
import Icon from './Icon.vue'
import { bytes, duration, stamp, value } from './measurements'
import ResourceChart from './ResourceChart.vue'
import AutomaticSummary from './AutomaticSummary.vue'

const props = defineProps<{ run: Experiment }>()
const scope = ref(position.resource_task)
const running = computed(() => active(props.run))
const period = ref(position.resource_period ?? (running.value ? 300 : 0))
const paused = ref(false)
const busy = ref(false)
const problem = ref('')
const saving = ref(false)
const data = shallowRef<UsageReport>()
const loadedPeriod = ref(period.value)
const summary = computed(() => scope.value ? data.value?.tasks.find(r=>r.task===scope.value) : data.value?.total)
const series = computed(() => data.value && (data.value.task || '') === scope.value && loadedPeriod.value === period.value ? data.value.series : [])
const live = computed(() => running.value && (!scope.value || data.value?.tasks.find(r=>r.task===scope.value)?.status==='RUNNING'))
const perCore = computed(() => t(' 核', ' cores'))
const periods = computed(() => [[300,t('5 分钟','5 min')],[1800,t('30 分钟','30 min')],[3600,t('1 小时','1 h')],[0,t('全程','All')]] as const)
const metrics = computed<{key:keyof UsagePoint; name:string}[]>(() => [
  {key:'cpu',name:t('CPU 使用量 · 核','CPU · cores')}, {key:'sm',name:t('最忙进程 GPU 利用率 · %','Busiest process GPU · %')},
  {key:'rss',name:t('内存 · GiB','Memory · GiB')}, {key:'vram',name:t('显存 · GiB','VRAM · GiB')},
])
const hints = computed<Record<string,string>>(() => ({
  history:t('历史登记只能查看已有计时。未采集的用量无法追溯。','Only recorded timers are available for imported runs.'),
  upgrade:t('请升级 Linux 计算端至 0.2.0+workbench.2 并重新连接，以监控新任务。','Upgrade the Linux core to 0.2.0+workbench.2 and reconnect to monitor new jobs.'),
  partial:t('部分体系缺少采样记录，合计可能不完整。','Some systems have no samples. Totals may be incomplete.'),
  interrupted:t('采样进程意外结束，报告保留已确认的区间。','Sampling was interrupted. Only recorded intervals are counted.'),
  cpu_incomplete:t('部分进程结束时的 CPU 计数低于已有采样。受影响的核时以 ≥ 标出观测下限，效率留空。','Some final CPU counters fell below earlier samples. Affected core-hours show a lower bound (≥) and efficiency is unavailable.'),
  accounting_unavailable:t('暂时无法读取 Slurm 记账，分配量可能延迟。','Slurm accounting is unavailable. Allocation records may be delayed.'),
  summary_unavailable:t('计算端未能保存汇总文件。','The core could not persist the experiment summary.'),
  syncing:t('正在同步更早的样本…','Syncing history…'),
  stale:t('采样未及时更新，已隐藏过期的实时读数。','Sampling is delayed. Stale live readings are hidden.'),
  sync_error:t('资源同步失败，请检查计算端记录或重连。','Resource sync failed. Check the remote records or reconnect.'),
  gaps:t('部分时段缺少采样，图中保留空缺。','Some intervals were not sampled and appear as gaps.'),
}))
function coreHours(row: UsageSummary) {
  const lower = row.cpu_hours_lower_bound
  if (lower == null) return value(row.cpu_hours,'',6)
  // Rounding up would overstate a lower bound.
  return '≥ ' + value(Math.floor(lower * 1e6) / 1e6,'',6)
}
const stats = computed(() => {
  const r = summary.value
  const budget = data.value?.budget
  if (!r) return []
  return [
    ...(budget?.concurrent && !budget.automatic ? [
      [t('填写并发 / 最多并发','Workers set / peak tasks'), num(budget.workers)+' / '+num(budget.concurrent)],
      [t('每任务线程预算','Thread budget per task'), num(budget.threads)],
      [t('CUDA 需求','CUDA required'), budget.uses_cuda ? t('是','Yes') : t('否','No')],
      ...(budget.cpus_per_task ? [
        [t('每任务申请 CPU / GPU','Requested CPUs / GPUs per task'), num(budget.cpus_per_task)+' / '+num(budget.gpus_per_task)],
        [t('同时申请上限 CPU / GPU','Peak request CPUs / GPUs'), num(budget.cpus_per_task*budget.concurrent)+' / '+
          num(budget.gpus_per_task == null ? null : budget.gpus_per_task*budget.concurrent)],
      ] : [
        [t('实验 CPU 并发预算','Experiment CPU budget'), num(budget.threads*budget.concurrent)],
        [t('用户 CPU 上限','User CPU limit'), num(budget.cpu_budget)],
      ]),
    ] : []),
    [t('开始时间','Started'), stamp(r.start)], [t('结束时间','Ended'), stamp(r.end)],
    [t('实际运行用时','Active time'), duration(r.elapsed)], [t('各体系累计用时','Summed task time'), duration(r.cumulative)],
    [t('排队时间','Queue time'), duration(r.queue)], [t('续跑前暂停','Paused before resume'), duration(r.paused)],
    [t('CPU 实耗 · 核时','CPU core-hours'), coreHours(r)],
    [t('CPU 分配 · 核时','Allocated core-hours'), value(r.allocated_hours,'',6)],
    [t('CPU 使用效率','CPU efficiency'), value(r.efficiency,'%',1)],
    [t('GPU 分配 · 卡时','Allocated GPU-hours'), value(r.gpu_hours,'',6)],
    [t('GPU 平均利用率','Mean GPU usage'), value(r.gpu_average,'%',1)],
    [t('有效 GPU 采样','GPU coverage'), duration(r.gpu_seconds || null)],
    [t('内存峰值','Peak RSS'), bytes(r.peak_rss)], [t('显存峰值','Peak VRAM'), bytes(r.peak_vram)],
    [t('尝试 / 收敛','Attempts / converged'), num(r.attempted)+' / '+num(r.converged)],
    [t('尝试数 / 小时','Attempts per hour'), value(r.throughput,'',1)],
    ...(data.value?.slurm ? [[t('Slurm CPU 记账 · 核时','Slurm total CPU-hours'),value(r.slurm_cpu_hours,'',6)],
      [t('Slurm 挂起累计','Slurm suspended task time'), duration(r.suspended)]] : []),
  ]
})
let serial = 0
let timer: number
let settle = 0
function stop() {
  serial++
  window.clearTimeout(timer)
  busy.value = false
}
async function read(manual = false) {
  stop()
  const request = serial
  if (!manual && (paused.value || document.hidden)) return
  busy.value = true
  problem.value = ''
  const path = `/experiments/${props.run.id}/resources`
  try {
    const page = await api<UsageReport>(path+query({task:scope.value,window:period.value,cache_only:!connected.value || paused.value ? 1:0}))
    if (request !== serial) return
    data.value = page
    loadedPeriod.value = period.value
    if (page.offline && connected.value && !desktopSsh.value && !paused.value) connected.value = false
  } catch (error) { if (request === serial) problem.value = String(error) }
  finally {
    if (request === serial) {
      busy.value = false
      const more = data.value?.warnings.includes('syncing')
      if (connected.value && !paused.value && (more || running.value || settle > 0)) {
        if (!more && !running.value) settle--
        timer = window.setTimeout(() => void read(), more ? 400 : running.value ? 5000 : 11000)
      }
    }
  }
}
function visibility() {
  if (document.hidden) stop()
  else if (!paused.value && (running.value || settle > 0 || !data.value || data.value.warnings.includes('syncing'))) void read()
}
watch([scope, period], () => {
  position.resource_task = scope.value
  position.resource_period = period.value
  void read(true)
})
watch([connected,running], ([online,active], old) => {
  if (old?.[1] && !active) settle = 2
  if (online && !paused.value) void read()
  else stop()
}, {immediate:true})
if (!connected.value) void read(true)
watch(paused, frozen => frozen ? stop() : void read(true))
document.addEventListener('visibilitychange', visibility)
onBeforeUnmount(() => { stop(); document.removeEventListener('visibilitychange', visibility) })
async function save() {
  saving.value = true
  try { await exportUsage(props.run.id, paused.value || !connected.value) }
  catch (error) { report(error) }
  finally { saving.value = false }
}
</script>

<template>
  <div class="resource-monitor">
    <div class="row wrap resource-controls">
      <label class="inline">{{t('监控范围','Scope')}}
        <select v-model="scope" data-test="resource-scope">
          <option value="">{{t('全部体系','All systems')}}</option>
          <option v-for="name in run.systems" :key="name">{{name}}</option>
        </select>
      </label>
      <span v-if="summary?.nodes.length" class="muted">{{t('计算节点','Compute nodes')}} · {{summary.nodes.join(', ')}}</span>
      <span class="grow"></span>
      <span v-if="data?.demo" class="sample-tag">{{t('模拟数据','Simulated data')}}</span>
      <button v-if="running||paused" class="button small" @click="paused=!paused">
        <Icon :name="paused?'running':'pause'" :size="14"/>{{paused?t('恢复实时显示','Go live'):t('暂停刷新','Pause updates')}}
      </button>
      <button v-else class="icon" :disabled="!connected || busy" @click="read(true)" :title="t('刷新资源','Refresh usage')"><Icon name="refresh" :class="{spin:busy}"/></button>
      <button class="button small" :disabled="!data || saving || data.warnings.includes('syncing')" @click="save"><Icon name="download" :size="15"/>{{t('导出报告','Export report')}} CSV</button>
    </div>
    <p v-if="problem" class="notice warn">{{problem}}</p>
    <template v-if="summary && data">
      <AutomaticSummary v-if="run.resources?.automatic" :budget="run.resources" :run="run"/>
      <div class="resource-timestamp">
        <span v-if="!connected||(data.offline&&!paused)">{{t('离线缓存','Offline cache')}} · </span>
        <span v-else-if="paused">{{running?t('已暂停显示，采集仍在继续','Display paused. Sampling continues.'):t('已暂停显示，请恢复刷新查看最终报告','Display paused. Resume to see the final report.')}} · </span>
        {{t('上次同步','Last synced')}} {{stamp(data.synced)}} · {{t('实际用时','Active time')}} {{duration(summary.elapsed)}}
        <template v-if="summary.gpu_names.length"> · {{summary.gpu_names.join(', ')}}</template>
      </div>
      <div class="notice warn" v-if="data.warnings.length">{{data.warnings.map(w=>hints[w]).join(' ')}}</div>
      <div class="reading-grid" v-if="summary.instances">
        <div><small>{{live?t('CPU 使用量','CPU usage'):t('CPU 核时','CPU core-hours')}}</small>
          <strong>{{live?value(summary.current.cpu, perCore):coreHours(summary)}}</strong>
          <span v-if="live&&summary.current.cpus">{{t('分配','Allocated')}} {{summary.current.cpus}}{{perCore}} · {{value(summary.current.cpu==null?null:100*summary.current.cpu/summary.current.cpus,'%',1)}}</span>
          <span v-else>{{t('效率','Efficiency')}} {{value(summary.efficiency,'%',1)}}</span></div>
        <div><small>{{live?t('内存占用','Memory'):t('内存峰值','Peak memory')}}</small>
          <strong>{{bytes(live?summary.current.rss:summary.peak_rss)}}</strong>
          <span>{{live?t('峰值','Peak')+' '+bytes(summary.peak_rss):t('采样覆盖','Sampled')+' '+duration(summary.sampled)}}</span></div>
        <div><small>{{live?t('GPU 利用率','GPU usage'):t('GPU 平均利用率','Mean GPU usage')}}</small>
          <strong>{{value(live?summary.current.sm:summary.gpu_average,'%',1)}}</strong>
          <span>{{t('最忙进程 · SM','Busiest process · SM')}}</span></div>
        <div><small>{{live?t('显存占用','VRAM'):t('显存峰值','Peak VRAM')}}</small>
          <strong>{{bytes(live?summary.current.vram:summary.peak_vram)}}</strong>
          <span>{{live?t('峰值','Peak')+' '+bytes(summary.peak_vram):t('分配卡时','GPU-hours')+' '+value(summary.gpu_hours,'',5)}}</span></div>
      </div>
      <template v-if="summary.instances">
        <div class="row wrap">
          <h3>{{t('资源曲线','Resource history')}}</h3><span class="grow"></span>
          <div class="resource-range">
            <button v-for="[seconds,text] in periods" :key="seconds" :aria-pressed="period===seconds" @click="period=seconds">{{text}}</button>
          </div>
        </div>
        <div class="resource-charts">
          <ResourceChart v-for="metric in metrics" :key="metric.key" :metric="metric.key" :label="metric.name" :series="series" :loading="busy&&!series.length"/>
        </div>
      </template>
      <p v-else-if="running" class="muted">{{t('等待体系启动和首次采样。默认每 5 秒采集一次。','Waiting for a worker and its first sample. Default interval is 5 seconds.')}}</p>
      <h3>{{t('资源消耗报告','Resource report')}} · {{scope||t('全部体系','All systems')}}</h3>
      <div v-if="summary.source==='ap'" class="notice">{{t('现有 CPU 秒数来自 AP 记录，未覆盖整个进程树。','Recorded AP CPU time covers only the calculation stage.')}}</div>
      <div v-if="summary.source==='slurm'" class="notice">{{t('缺少体系采样，以下用时和 CPU 消耗来自 Slurm 记账。','Worker samples are unavailable. Times and CPU usage come from Slurm accounting.')}}</div>
      <p class="muted">{{data.budget?.concurrent ? t('并发与申请上限来自实验配置。分配量和实耗按所选范围统计。','Concurrency and requests come from the experiment plan. Allocation and usage follow the selected scope.') :
        t('此记录没有已核验的资源预算。','No verified resource budget was recorded.')}}</p>
      <dl class="report-stats">
        <div v-for="[name,text] in stats" :key="name"><dt>{{name}}</dt><dd>{{text}}</dd></div>
      </dl>
      <details class="resource-notes">
        <summary>{{t('统计口径与缺失值','How these figures are calculated')}}</summary>
        <p>{{t('用时合并并行运行区间，排队按各体系等待区间的并集计算。CPU 核时取进程树实际 CPU 秒数。Slurm 记账还可能包含启动和采样进程。','Active time merges overlapping work. Queue time merges waiting intervals. CPU hours use process-tree CPU time. Slurm accounting can include launch and monitoring overhead.')}}</p>
        <p>{{t('RSS 可能重复计算共享内存。峰值按同一时段的采样汇总，短时尖峰可能漏采。GPU 利用率取当时最忙的已核实进程，平均值只覆盖有效采样时段。','RSS may count shared pages twice. Peaks use simultaneous samples and can miss short spikes. GPU usage is the busiest verified process, averaged only over observed intervals.')}}</p>
        <p>{{t('曲线按时间加权，较早数据按分钟汇总。未分配、驱动不支持或记录缺失的指标显示为 —。','Charts use time-weighted averages with minute summaries for older records. Unallocated, unsupported and missing measurements are shown as —.')}}</p>
      </details>
      <div class="table-scroll limited">
        <table class="resource-tasks">
          <thead><tr><th>{{t('体系','System')}}</th><th>{{t('节点','Node')}}</th><th>{{t('状态','State')}}</th>
            <th>{{t('用时','Time')}}</th><th>{{running?'CPU':t('CPU 核时','Core-hours')}}</th>
            <th>{{running?t('内存','Memory'):t('内存峰值','Peak RSS')}}</th><th>{{running?'GPU':t('GPU 均值','Mean GPU')}}</th>
            <th>{{running?t('显存','VRAM'):t('显存峰值','Peak VRAM')}}</th></tr></thead>
          <tbody><tr v-for="row in data.tasks" :key="row.task" :class="{selected:row.task===scope}" @click="scope=row.task">
            <td><button class="link">{{row.task}}</button></td><td>{{row.nodes.join(', ')||'—'}}</td>
            <td><Badge :state="row.status"/></td><td>{{duration(row.elapsed)}}</td>
            <td>{{running?value(row.current.cpu,perCore):coreHours(row)}}</td>
            <td>{{bytes(running?row.current.rss:row.peak_rss)}}</td>
            <td>{{value(running?row.current.sm:row.gpu_average,'%',1)}}</td>
            <td>{{bytes(running?row.current.vram:row.peak_vram)}}</td></tr></tbody>
        </table>
      </div>
      <details v-if="data.tasks.some(row=>row.hardware.length)">
        <summary>{{t('计算节点 · 各次运行的可见资源','Compute nodes · resources visible to each worker')}}</summary>
        <div class="table-scroll limited"><table>
          <thead><tr><th>{{t('体系','System')}}</th><th>{{t('节点','Node')}}</th><th>Job ID</th><th>CPU</th>
            <th>{{t('可见核数','Visible CPUs')}}</th><th>{{t('核数上限','CPU cap')}}</th><th>{{t('内存上限','RAM cap')}}</th><th>GPU</th></tr></thead>
          <tbody><template v-for="row in data.tasks" :key="row.task">
            <tr v-for="(machine,i) in row.hardware" :key="i"><td>{{row.task}}</td><td>{{machine.node}}</td>
              <td>{{machine.job||'—'}}</td><td>{{machine.cpu}}</td><td>{{machine.visible}}</td>
              <td>{{value(machine.cpu_limit)}}</td><td>{{bytes(machine.memory_limit)}}</td><td>{{machine.gpus.join(', ')||'—'}}</td></tr>
          </template></tbody>
        </table></div>
      </details>
      <details v-if="data.slurm&&data.tasks.some(row=>row.jobs.length)">
        <summary>{{t('各次调度分配与记账','Allocation and accounting by job')}}</summary>
        <div class="table-scroll limited"><table>
          <thead><tr><th>{{t('体系','System')}}</th><th>Job ID</th><th>{{t('节点','Node')}}</th><th>{{t('状态','State')}}</th><th>CPU</th><th>GPU</th><th>{{t('内存配额','RAM limit')}}</th><th>{{t('分配时长','Allocation time')}}</th><th>MaxRSS · batch</th></tr></thead>
          <tbody><template v-for="row in data.tasks" :key="row.task">
            <tr v-for="job in row.jobs" :key="job.job"><td>{{row.task}}</td><td>{{job.job}}</td><td>{{job.node||'—'}}</td><td>{{job.state}}</td>
              <td>{{job.cpus??'—'}}</td><td>{{job.gpus??'—'}}</td><td>{{bytes(job.memory)}}</td><td>{{duration(job.seconds)}}</td><td>{{bytes(job.max_rss)}}</td></tr>
          </template></tbody>
        </table></div>
      </details>
    </template>
    <div v-else-if="busy" class="empty"><Icon name="refresh" class="spin"/>{{t('正在读取采样…','Loading samples…')}}</div>
  </div>
</template>
