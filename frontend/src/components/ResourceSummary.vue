<script setup lang="ts">
import { computed } from 'vue'
import type { Plan, Settings } from '../api/types'
import { num, t } from '../locales'
import { describeGres } from '../stores/slurm'
import { gpuRequest } from './slurm'
import Icon from './Icon.vue'
import { quantityName, quantityTotal } from './parameterText'
import type { Estimate, ResourceFields } from './resourcePlan'

const props = defineProps<{
  view: Estimate; estimate: Estimate; fields: ResourceFields; plan?: Plan; settings: Settings
  task: boolean; demo: boolean
}>()
const method = computed(() => props.plan?.generator ?? props.settings.generation?.name ?? 'airss')
const quantity = computed(() => quantityTotal(method.value, !!props.settings.replay))
const pending = computed(() => t('待检查','Pending check'))
const slurm = computed(() => props.settings.slurm)
const unknownGenerator = computed(() => props.settings.profile && !props.settings.generation && !props.plan)
const countLabel = computed(() => props.settings.replay ? t('每体系候选上限','Candidate limit per system')
  : quantityName(method.value, props.task))
const hostDefault = computed(() => t('站点默认','Site default'))
const single = computed(() => props.view.tasks === 1 && !props.task && props.view.airss)
const threadLabel = (threads: number) => t(
  (props.task ? '每任务 ' : '每体系 ') + threads + ' 线程',
  threads + (threads === 1 ? ' thread' : ' threads') + (props.task ? ' per task' : ' per system'),
)
const batchSummary = computed(() => {
  const { batch, tasks, attempts, airss } = props.view
  if (!airss || !batch) return
  const size = num(batch)
  const limit = t(`每批最多 ${size} 次`, `Up to ${size} ${batch === 1 ? 'attempt' : 'attempts'} per batch`)
  if (!tasks || tasks * props.fields.count !== attempts) return limit
  const count = Math.ceil(props.fields.count / batch)
  return t(`${limit}，共 ${num(count)} 批`, `${limit} · ${num(count)} ${count === 1 ? 'batch' : 'batches'}`)
})
const differences = computed(() => {
  const labels = {
    tasks: t('任务数','Tasks'), attempts: quantity.value, concurrent: t('并发上限','Concurrency'),
    threads: t('线程预算','Threads'), demand: 'CPU', gpuTotal: 'GPU', batch: t('批量上限','Chunk limit'),
    generator: t('生成设备','Generation device'), generationThreads: t('生成线程','Generation threads'),
    generationTimeout: t('生成时限 (s)','Generator timeout (s)'), limit: t('CPU 上限','CPU limit'),
  }
  return (Object.keys(labels) as (keyof typeof labels)[])
    .filter(key => props.estimate[key] !== props.view[key])
    .map(key => [labels[key], props.estimate[key] ?? pending.value, props.view[key] ?? pending.value])
})
function duration(seconds: number) {
  if (!Number.isFinite(seconds) || seconds <= 0) return '—'
  if (seconds % 3600 === 0) return num(seconds / 3600) + t(' 小时',' h')
  if (seconds % 60 === 0) return num(seconds / 60) + t(' 分钟',' min')
  return seconds + t(' 秒',' s')
}
</script>

<template>
  <section class="budget" aria-live="polite" data-test="budget">
    <div class="budget-head">
      <h3>{{plan ? t('资源与时限','Resources and limits') : t('本次资源估算','Resource estimate')}}</h3>
      <span v-if="plan" class="result" :class="{changed:differences.length}">
        <Icon :name="differences.length ? 'alert' : 'done'" :size="15"/>
        {{demo ? t('模拟核验','Simulated check') : t('计算端核验','Verified by the computing host')}}
        · {{differences.length ? t('与估算有差异','Differs from estimate') : t('与估算一致','Matches the estimate')}}
      </span>
    </div>
    <div class="totals">
      <div>
        <small>{{quantity}}</small>
        <span><strong>{{view.attempts == null ? pending : num(view.attempts)}}</strong>
          <small v-if="view.attempts != null && view.airss">{{t('次','')}}</small></span>
      </div>
      <div>
        <small>{{t('最多同时运行','Running at once')}}</small>
        <span><strong>{{view.concurrent ?? pending}}</strong>
          <small v-if="view.concurrent != null">{{task ? t('个任务',view.concurrent===1?'task':'tasks') : t('个体系',view.concurrent===1?'system':'systems')}}</small></span>
      </div>
      <div>
        <small>{{slurm ? t('同时申请 CPU','Peak CPU request') : t('CPU 预算','CPU budget')}}</small>
        <span><strong>{{view.demand ?? pending}}</strong>
          <small v-if="view.demand != null">{{slurm ? 'CPU' : t('逻辑核',view.demand===1?'logical CPU':'logical CPUs')}}</small></span>
      </div>
      <div>
        <small>{{slurm ? t('同时申请 GPU','Peak GPU request') : t('GPU 需求','GPU need')}}</small>
        <span><strong>{{slurm ? view.gpuTotal ?? pending : view.cuda == null ? pending : view.cuda ? 'CUDA' : t('无需 GPU','None')}}</strong>
          <small v-if="slurm && view.gpuTotal != null">{{t('张','GPU')}}</small></span>
      </div>
    </div>

    <div v-if="plan && differences.length" class="group changes">
      <h4><Icon name="alert" :size="16"/>{{t('估算与核验','Estimate vs. check')}}</h4>
      <dl>
        <template v-for="[title, before, after] in differences" :key="title">
          <dt>{{title}}</dt><dd>{{before}} → {{after}}</dd>
        </template>
      </dl>
    </div>

    <div class="group">
      <h4><Icon name="layers" :size="16"/>{{t('计算安排','Workload')}}</h4>
      <dl>
        <dt>{{task ? t('任务 ID','Task IDs') : t('研究体系','Systems')}}<template v-if="plan && plan.systems.length>8"> ({{num(plan.systems.length)}})</template></dt>
        <dd v-if="plan" class="systems" :tabindex="plan.systems.length > 8 ? 0 : undefined">{{plan.systems.join(' · ')}}</dd>
        <dd v-else>{{view.tasks ?? pending}}</dd>
        <template v-if="view.concurrent !== fields.workers">
          <dt>{{t('设置的并发上限','Workers set')}}</dt>
          <dd>{{fields.workers}}
            <small v-if="single">{{t('本次只有 1 个体系，手动模式下只运行 1 个搜索进程。','A single system uses one search process in manual mode.')}}</small>
          </dd>
        </template>
        <template v-if="!unknownGenerator">
          <dt>{{countLabel}}</dt>
          <dd>{{num(fields.count)}}{{view.airss ? t(' 次','') : ''}}
            <small v-if="batchSummary">{{batchSummary}}</small>
            <small v-else-if="!view.airss">{{t('每批最多处理','Batch limit')}} {{view.batch ?? pending}}{{t(' 个，取决于可用候选数量。',', subject to available inputs.')}}</small>
          </dd>
        </template>
        <template v-else><dt>{{t('批量与时限','Batch and timeout')}}</dt><dd>{{pending}}</dd></template>
      </dl>
    </div>

    <div class="group">
      <h4><Icon name="environments" :size="16"/>{{t('资源分配','Allocation')}}</h4>
      <dl>
        <dt>{{slurm ? t('CPU 申请','CPU request') : t('CPU 分配','CPU allocation')}}</dt>
        <dd>
          <span v-if="view.demand != null">{{view.concurrent}} × {{view.cpus}} = {{view.demand}} CPU</span>
          <span v-else>{{pending}}</span>
          <small v-if="!slurm">{{t('本次上限','CPU limit')}} {{view.limit ?? t('未验证','Unverified')}}</small>
          <small v-else>{{t('每任务','Per task')}} {{view.cpus ?? pending}} CPU · {{view.gpus ?? pending}} GPU</small>
        </dd>
        <template v-if="!settings.replay">
          <dt>{{t('结构生成','Generation device')}}</dt>
          <dd>{{view.generator?.toUpperCase() ?? pending}}
            <small v-if="view.generationThreads">{{threadLabel(view.generationThreads)}}</small>
          </dd>
        </template>
        <template v-if="settings.relaxation.backend || settings.replay">
          <dt>{{settings.replay ? t('仅弛豫已有结构','Replay only') : t('结构弛豫','Relaxation device')}}</dt>
          <dd>{{settings.relaxation.device?.toUpperCase() ?? pending}}
            <small v-if="view.relaxThreads">{{threadLabel(view.relaxThreads)}}</small>
          </dd>
        </template>
      </dl>
    </div>

    <div v-if="slurm" class="group">
      <h4><Icon name="desktop" :size="16"/>Slurm</h4>
      <dl>
        <dt>{{t('分区','Partition')}}</dt><dd>{{slurm.partition || hostDefault}}</dd>
        <dt>{{t('账户','Account')}}</dt><dd>{{slurm.account || hostDefault}}</dd>
        <template v-if="slurm.gres">
          <dt>{{gpuRequest(String(slurm.gres))?t('GPU 型号与数量','GPU model and count'):t('自定义资源','Custom resources')}}</dt>
          <dd :title="'GRES · '+slurm.gres">{{describeGres(String(slurm.gres))}}</dd>
        </template>
        <dt>{{t('内存','Memory')}}</dt><dd>{{slurm.memory || hostDefault}}</dd>
        <dt>{{t('作业时限','Job limit')}}</dt><dd>{{slurm.time_limit || hostDefault}}</dd>
      </dl>
      <small>{{t('排队和配额可能降低并发。给单个任务多分配 GPU 不会拆分搜索。','Queues and quotas may reduce concurrency. Extra GPUs do not split a single search.')}}</small>
    </div>

    <div class="group">
      <h4><Icon name="clock" :size="16"/>{{t('运行时限','Time limits')}}</h4>
      <dl>
        <template v-if="!unknownGenerator && view.airss && view.seconds != null && view.batch">
          <dt>{{t('每批超时','Batch timeout')}}</dt>
          <dd>{{duration(view.seconds)}}
            <small v-if="view.generationTimeout == null && view.seconds === fields.timeout * view.batch">
              {{num(view.batch)}}{{t(' 次','')}} × {{duration(fields.timeout)}}
            </small>
            <small v-else>{{t('每次预算','Per attempt')}} {{duration(fields.timeout)}}</small>
          </dd>
          <template v-if="view.tailSeconds">
            <dt>{{t('最后一批','Last batch')}}</dt>
            <dd>{{duration(view.tailSeconds)}} <small>{{num(view.tail)}} {{t('次尝试',view.tail===1?'attempt':'attempts')}}</small></dd>
          </template>
        </template>
        <template v-else-if="settings.relaxation.backend || view.airss">
          <dt>{{t('每个候选超时','Candidate timeout')}}</dt><dd>{{duration(fields.timeout)}}</dd>
        </template>
        <template v-if="!view.airss && !settings.replay && (settings.generation || plan)">
          <dt>{{t('候选池准备时限','Pool preparation timeout')}}</dt><dd>{{duration(view.generationTimeout ?? fields.timeout)}}</dd>
        </template>
        <template v-else-if="view.generationTimeout != null">
          <dt>{{t('生成器独立时限','Generator timeout')}}</dt><dd>{{duration(view.generationTimeout)}}</dd>
        </template>
        <dt>{{task ? t('每任务总时限','Total per task') : t('每体系总时限','Total per system')}}</dt>
        <dd v-if="fields.total === ''">{{t('不另设时限','No extra limit')}}</dd>
        <dd v-else>{{duration(fields.total)}} <small>{{t('每批还受剩余时间限制','Remaining time caps each batch')}}</small></dd>
      </dl>
    </div>
    <small class="footnote">
      <template v-if="view.airss && view.batch && view.batch > 1">{{t('同一批的尝试共用超时时间。','Attempts in each batch share one timeout.')}}</template>
      {{t('启动后可在资源监控中查看实际耗时和资源用量。','Check the resource monitor after launch for elapsed time and actual usage.')}}
    </small>
  </section>
</template>

<style scoped>
.budget {
  container-type: inline-size; min-width: 0; overflow-wrap: anywhere;
  border: 1px solid var(--edge); border-radius: 10px; background: var(--surface);
  font-size: 13.5px; line-height: 1.55; --inset: 18px;
}
.budget-head, .result, h4, .totals span { display: flex; align-items: center; gap: 7px }
.budget-head { padding: 14px var(--inset) 0; flex-wrap: wrap; justify-content: space-between }
.result { color: var(--green); font-size: 12.5px; font-weight: 500 }
.result.changed, .changes h4 { color: var(--orange) }
.changes { background: var(--warning) }
.totals {
  display: grid; grid-template-columns: repeat(4,minmax(0,1fr));
  padding: 15px 0; border-bottom: 1px solid var(--edge); row-gap: 12px;
}
.totals > div { padding: 0 var(--inset); display: flex; flex-direction: column; justify-content: space-between }
.totals > div + div { box-shadow: inset 1px 0 var(--edge) }
.totals span { align-items: baseline; flex-wrap: wrap; margin-top: 3px; gap: 0 5px }
.totals strong { font-size: 19px; line-height: 1.35; font-weight: 570 }
.group { display: grid; grid-template-columns: 25% minmax(0, 1fr); padding: 13px 0; row-gap: 6px }
.group + .group { border-top: 1px solid var(--rule) }
h4 { align-self: start; font-size: inherit; font-weight: 600; margin: 0; color: var(--ink) }
h4 svg { color: var(--muted) }
dl { margin: 0; grid-template-columns: minmax(0,1fr) minmax(0,2fr); gap: 8px 0 }
h4, dt, dd, .group > small { padding: 0 var(--inset); min-width: 0 }
dd { text-align: left }
dd:has(small) {
  display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: calc(2 * var(--inset)); align-items: baseline;
}
dd.systems { display: block; max-height: 6.2em; overflow-y: auto }
.group > small { grid-column: 2 }
.footnote {
  display: block; background: var(--tint); border-top: 1px solid var(--rule);
  padding: 10px var(--inset); border-radius: 0 0 10px 10px;
}
@container (max-width: 610px) {
  .budget-head, .totals, .group, .footnote { --inset: 13px }
  .group { grid-template-columns: minmax(0,1fr); row-gap: 9px }
  .totals { grid-template-columns: repeat(2,minmax(0,1fr)) }
  .totals > div:nth-child(odd) { box-shadow: none }
  .group > small { grid-column: 1 }
}
@container (max-width: 480px) {
  dl { grid-template-columns: minmax(0,42%) minmax(0,1fr) }
  dd:has(small) { grid-template-columns: minmax(0,1fr); column-gap: 0 }
  .totals strong { font-size: 17px }
}
</style>
