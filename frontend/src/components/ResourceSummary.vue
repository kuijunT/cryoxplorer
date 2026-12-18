<script setup lang="ts">
import { computed } from 'vue'
import type { Plan, Settings } from '../api/types'
import { num, t } from '../locales'
import { quantityTotal } from './parameterText'
import type { Estimate, ResourceFields } from './resourcePlan'

const props = defineProps<{
  view: Estimate; estimate: Estimate; fields: ResourceFields; plan?: Plan; settings: Settings
  task: boolean; demo: boolean
}>()
const quantity = computed(() => quantityTotal(props.plan?.generator ?? props.settings.generation?.name ?? 'airss', !!props.settings.replay))
const pending = computed(() => t('待检查','Pending check'))
const slurm = computed(() => props.settings.slurm)
const unknownGenerator = computed(() => props.settings.profile && !props.settings.generation && !props.plan)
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
  if (seconds % 3600 === 0) return num(seconds / 3600) + t(' 小时',' h')
  if (seconds % 60 === 0) return num(seconds / 60) + t(' 分钟',' min')
  return seconds + ' s'
}
</script>

<template>
  <div class="budget" aria-live="polite" data-test="budget">
    <h3>{{plan ? demo ? t('模拟核验','Simulated check') : t('计算端核验','Verified by the computing host') : t('本次资源估算','Resource estimate')}}</h3>
    <div class="totals">
      <div><small>{{quantity}}</small><strong>{{view.attempts == null ? pending : num(view.attempts)}}</strong></div>
      <div><small>{{t('最多并发任务','Peak tasks')}}</small><strong>{{view.concurrent ?? pending}}</strong></div>
      <div><small>{{slurm ? t('同时申请 CPU','Peak CPU request') : t('CPU 并发预算','CPU budget')}}</small><strong>{{view.demand ?? pending}}</strong></div>
      <div><small>{{slurm ? t('同时申请 GPU','Peak GPU request') : t('GPU 需求','GPU need')}}</small>
        <strong>{{slurm ? view.gpuTotal ?? pending : view.cuda == null ? pending : view.cuda ? 'CUDA' : t('无需 GPU','None')}}</strong>
      </div>
    </div>
    <p>{{t('填写并发','Workers set')}} {{fields.workers}} · {{t('独立任务','Independent tasks')}} {{view.tasks ?? pending}}
      · {{t('每任务线程','Threads per task')}} {{view.threads ?? pending}}</p>
    <p v-if="view.tasks === 1 && !task && view.airss" class="single">{{t('本次只有 1 个体系，最多同时运行 1 个任务。要增加搜索次数，请返回第 2 步修改尝试上限。','Only one system can run here. Increase attempts in step 2 for more searches.')}}</p>
    <p v-if="view.demand != null">{{view.concurrent}} × {{view.cpus}} = {{view.demand}} CPU
      <template v-if="!slurm"> · {{t('可用上限','Limit')}} {{view.limit ?? t('未验证','Unverified')}}</template>
    </p>
    <p v-if="!settings.replay">{{t('生成设备','Generation device')}} {{view.generator?.toUpperCase() ?? pending}}
      <template v-if="view.generationThreads"> · {{t('生成线程预算','Generation threads')}} {{view.generationThreads}}</template>
      <template v-if="settings.relaxation.backend"> · {{t('弛豫设备','Relaxation device')}} {{settings.relaxation.device?.toUpperCase()}} · {{view.relaxThreads}} CPU</template>
    </p>
    <p v-else>{{t('重放固定输入，仅弛豫','Replay · relaxation only')}} · {{settings.relaxation.device}}</p>
    <template v-if="slurm">
      <p v-if="slurm.partition || slurm.account || slurm.gres">
        {{t('分区','Partition')}} {{slurm.partition || t('站点默认','Site default')}} ·
        {{t('账户','Account')}} {{slurm.account || t('站点默认','Site default')}}
        <template v-if="slurm.gres"> · GRES {{slurm.gres}}</template>
      </p>
      <p>Slurm · {{t('每任务申请','Per task')}} {{view.cpus ?? pending}} CPU · {{view.gpus ?? pending}} GPU
        · {{t('内存','Memory')}} {{slurm.memory || t('站点默认','Site default')}} · {{t('作业时限','Job limit')}} {{slurm.time_limit || t('站点默认','Site default')}}</p>
      <p>{{t('数组分批、排队与站点配额可能降低并发。单任务多卡不会拆分搜索。','Array batches, queues and quotas may reduce concurrency. Extra GPUs do not split a search.')}}</p>
    </template>
    <p v-if="unknownGenerator">{{t('生成器批量与时限','Generator batch and timeout')}} · {{pending}}</p>
    <p v-else-if="view.airss && view.seconds != null">
      {{t('每次调用最多尝试','Attempts per call up to')}} {{view.batch}} · {{t('调用时限至多','Call limit up to')}} {{duration(view.seconds)}}
      <template v-if="view.tailSeconds"> · {{t('末批','Last chunk')}} {{view.tail}} → {{duration(view.tailSeconds)}}</template>
    </p>
    <p v-else-if="!view.airss">
      {{t('每批最多处理','Process up to')}} {{view.batch ?? pending}} {{t('个，受可用候选数限制。','per chunk, subject to available inputs.')}}
      <template v-if="!settings.replay">{{t('候选池准备单独计时。','Pool preparation has a separate timeout.')}}</template>
    </p>
    <p v-if="!view.airss && !settings.replay && (settings.generation || plan)">{{t('候选池准备时限','Pool preparation timeout')}} {{view.generationTimeout ?? fields.timeout}} s</p>
    <p v-else-if="view.generationTimeout != null">{{t('生成器独立时限','Generator timeout')}} {{view.generationTimeout}} s</p>
    <p><template v-if="view.airss || settings.relaxation.backend">{{t('候选预算','Per candidate')}} {{fields.timeout}} s · </template>{{t('累计时限','Cumulative limit')}} {{fields.total === '' ? t('未设置','Unset') : fields.total + ' s'}}
      <template v-if="fields.total !== ''"> · {{t('调用受剩余时间限制','Remaining time caps each call')}}</template>
    </p>
    <small>{{t('预算用于规划，实际用量见运行后的资源监控。','For planning only. See Resource monitor for measured usage.')}}</small>
    <template v-if="plan">
      <p v-if="!differences.length">{{t('核验结果与估算一致。','Matches the estimate.')}}</p>
      <p v-for="[title, before, after] in differences" :key="title" class="single">{{title}} · {{before}} → {{after}}</p>
    </template>
  </div>
</template>
<style scoped>
.budget { padding: 16px; border: 1px solid var(--edge); border-radius: 10px; background: var(--tint); overflow-wrap: anywhere; font-size: 13px; line-height: 1.65 }
.totals { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(110px,100%),1fr)); gap: 10px; margin: 12px 0; padding-bottom: 12px; border-bottom: 1px solid var(--edge) }
.totals strong { display: block; color: var(--ink); font-size: 17px; overflow-wrap: anywhere }
.single { color: var(--accent); font-weight: 500 }
.budget p + p { margin-top: 4px }
</style>
