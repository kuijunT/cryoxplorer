<script setup lang="ts">
import { computed, ref } from 'vue'
import { t } from '../locales'
import DurationField from './DurationField.vue'
import { suggestedWorkers, type Estimate, type ResourceFields } from './resourcePlan'

const props = defineProps<{
  view: Estimate; task: boolean; slurm: boolean; relax: boolean; simple: boolean; copied: boolean
  supportsCap: boolean
}>()
const fields = defineModel<ResourceFields>({ required: true })
const saved = defineModel<Partial<ResourceFields>>('original')
const advanced = defineModel<boolean>('advanced', { required: true })
const showAdvice = ref(false)
const trial = ref(false)
const workers = computed(() => suggestedWorkers(props.view, fields.value.cap !== ''))
const preset = computed(() => {
  if (!props.simple || props.slurm || fields.value.cap === '') return
  const { limit, tasks, cuda } = props.view
  if (!limit || !tasks) return
  if (!props.relax && tasks >= 4 && limit >= 4) return { workers: 4, chunk: 10, omp: 1, mkl: 1, timeout: 600 }
  if (cuda && limit >= 4) return { workers: 1, chunk: 5, omp: 4, mkl: 1, timeout: 1800 }
  if (props.relax && tasks >= 8 && limit >= 32) return { workers: 8, chunk: 5, omp: 4, mkl: 1, timeout: 1800 }
})
const comparePreset = ref(false)
const proposal = computed<Partial<ResourceFields>>(() => {
  if (trial.value && props.simple) return { count: 1, workers: 1, chunk: 1, omp: 1, mkl: 1, timeout: 600, total: '' }
  if (comparePreset.value && preset.value) return { ...preset.value, total: '' }
  return workers.value ? { workers: workers.value } : {}
})
const labels = computed(() => ({
  workers: t('最多同时运行的任务数','Maximum concurrent tasks'),
  count: t('每体系尝试上限','Attempts per system'),
  chunk: t('每批尝试数','Attempts per chunk'), omp: 'OpenMP', mkl: 'MKL',
  timeout: t('候选超时 (s)','Candidate timeout (s)'), total: t('累计时限 (s)','Cumulative limit (s)'),
  cap: t('CPU 上限','CPU limit'),
}))
const changes = computed(() => (Object.keys(proposal.value) as (keyof ResourceFields)[])
  .filter(key => fields.value[key] !== proposal.value[key]))
function apply() {
  const before = Object.fromEntries(changes.value.map(key => [key, fields.value[key]]))
  saved.value = { ...before, ...saved.value }
  fields.value = { ...fields.value, ...proposal.value }
  showAdvice.value = false
}
function restore() {
  fields.value = { ...fields.value, ...saved.value }
  saved.value = undefined
  showAdvice.value = false
}
</script>

<template>
  <div class="stack space resource-controls-form">
    <div v-if="!slurm" class="row wrap">
      <button type="button" class="button small" :aria-pressed="showAdvice" @click="showAdvice=true">{{t('推荐设置','Recommendations')}}</button>
      <button type="button" class="button small" :aria-pressed="!showAdvice" @click="showAdvice=false">{{t('自定义','Custom')}}</button>
      <button v-if="saved" type="button" class="button small" @click="restore">{{t('恢复原设置','Restore settings')}}</button>
    </div>
    <label v-if="!slurm">{{t('本次 CPU 上限（可选）','CPU limit for this run (optional)')}}
      <input v-model.number="fields.cap" name="cpu_budget" type="number" min="1" data-test="cpu-cap" :placeholder="t('未指定','Unspecified')">
      <small>{{t('逻辑 CPU。留空时推荐从单任务开始。上限不写入模板。','Logical CPUs. Start with one task on an unspecified budget. This limit stays out of templates.')}}</small>
      <small v-if="!supportsCap">{{t('旧计算端仅支持在本页面核对自定上限。','With this older agent, only this page checks the custom limit.')}}</small>
    </label>
    <div v-if="showAdvice && !slurm" class="advice">
      <div v-if="simple" class="row wrap">
        <button type="button" class="button small" :aria-pressed="!trial && !(comparePreset && preset)" @click="trial=false;comparePreset=false">{{t('按当前线程','Keep threads')}}</button>
        <button type="button" class="button small" :aria-pressed="trial" @click="trial=true;comparePreset=false">{{t('单次试算','Single trial')}}</button>
        <button v-if="preset" type="button" class="button small" :aria-pressed="comparePreset" @click="trial=false;comparePreset=true">{{t('小批量试算','Batch trial')}}</button>
      </div>
      <p v-if="trial && simple">{{t('每个体系仅尝试 1 次。此操作会同时调整主页面的尝试次数。','One attempt per system. This also changes the attempt count in the editor.')}}</p>
      <p v-else-if="comparePreset && preset">{{t('根据体系数、设备与指定预算提供试算起点。请比较实测吞吐量。','Trial based on task count, device and budget. Compare measured throughput.')}}</p>
      <p v-else-if="workers === null">{{t('任务数或生成器资源待检查。请先核对生成器配置。','Check the generator configuration to establish task count and generator resources.')}}</p>
      <p v-else-if="!workers">{{t('当前预算不足以运行一个任务。请降低线程或调整额度。','Insufficient budget for one task. Reduce threads or adjust the limit.')}}</p>
      <p v-else-if="view.cuda || fields.cap === ''">{{view.cuda ? t('直接 CUDA 限制为 1 个任务。','Direct CUDA allows one worker.') : t('未指定个人额度，先从 1 个任务开始。','No personal limit set. Start with one worker.')}}</p>
      <p v-else>{{t('按体系数和可容纳的任务数取小值','Use the smaller of task count and available CPU slots')}} · min({{view.tasks}}, ⌊{{view.limit}} / {{view.threads}}⌋) = {{workers}}</p>
      <ul v-if="changes.length">
        <li v-for="key in changes" :key="key" :class="{important:key==='count'}">{{labels[key]}} · {{fields[key] === '' ? '—' : fields[key]}} → {{proposal[key] === '' ? '—' : proposal[key]}}</li>
      </ul>
      <p v-else-if="Object.keys(proposal).length">{{t('当前设置已符合建议。','Current settings match.')}}</p>
      <button v-if="changes.length" type="button" class="button small primary" @click="apply">{{t('应用建议','Apply recommendations')}}</button>
    </div>
    <p v-if="copied" class="muted">{{t('沿用原配置。请结合本次环境重新检查。','Original values loaded. Recheck against this environment.')}}</p>
    <div class="fields">
      <label>{{task ? labels.workers : t('最多同时运行的体系数','Maximum concurrent systems')}}
        <input v-model.number="fields.workers" name="workers" type="number" min="1" required data-test="workers">
        <small>{{task ? t('按独立任务 ID 计数。','Counts unique task IDs.') : t('每个独立体系最多运行一个搜索进程。','Each distinct system runs at most one search process.')}}</small>
      </label>
      <label v-if="simple && !slurm && !advanced && !copied && fields.mkl === 1">{{t('每任务逻辑 CPU','Logical CPUs per task')}}
        <input v-model.number="fields.omp" name="omp_num_threads" type="number" min="1" required data-test="simple-cpu">
        <small>{{t('调整 OpenMP 线程数，MKL 保持 1。','Sets OpenMP threads and keeps MKL at 1.')}}</small>
      </label>
      <label v-else>{{t('每任务线程预算','Thread budget per task')}}
        <output>{{view.threads ?? t('待检查','Pending')}}</output>
        <small>{{t('在高级设置调整线程。取实际各阶段的最大需求。','Edit threads in Advanced. Uses the highest demand across active stages.')}}</small>
      </label>
    </div>
    <details @invalid.capture="($event.currentTarget as HTMLDetailsElement).open=true">
      <summary>{{t('高级设置 · 批量、线程与时限','Advanced · chunks, threads and limits')}}</summary>
      <div class="fields space">
        <label>{{view.airss ? t('每次调用最多尝试几个候选','Maximum attempts per call') : labels.chunk}}
          <input v-model.number="fields.chunk" name="chunk_size" type="number" min="1" required data-test="chunk">
          <small>{{view.airss ? t('增大批量可减少程序启动次数，进度更新与故障恢复粒度变粗。不会增加进程数。','Larger chunks can reduce program launches and make progress and recovery coarser. Process count stays fixed.') :
            t('限制候选处理批量。候选池准备遵循生成器配置。','Limits candidates processed together. Pool preparation follows generator settings.')}}</small>
        </label>
        <label>{{t('每任务 OpenMP 线程数','OpenMP threads per task')}}
          <input v-model.number="fields.omp" name="omp_num_threads" type="number" min="1" required @input="advanced=true" data-test="omp">
          <small>{{t('设置每个任务的 OpenMP 并行线程。','Controls parallel OpenMP work in each task.')}}</small>
        </label>
        <label>{{t('每任务 MKL 线程数','MKL threads per task')}}
          <input v-model.number="fields.mkl" name="mkl_num_threads" type="number" min="1" required @input="advanced=true" data-test="mkl">
          <small>{{t('用于 MKL 数学运算。与 OpenMP 取较大值。','MKL math threads. Budget the larger of MKL and OpenMP.')}}</small>
        </label>
        <DurationField v-model="fields.timeout" :label="t('每个候选的超时预算','Timeout per candidate')">
          {{view.airss ? t('按本批实际尝试数合并计算。','Multiplied by actual attempts in this call.') : t('独立生成器可另设准备时限。','A generator may specify its own preparation timeout.')}}
        </DurationField>
        <DurationField v-model="fields.total" optional :label="task ? t('每任务累计运行时限','Cumulative limit per task') : t('每体系累计运行时限','Cumulative limit per system')">
          {{t('续跑沿用已累计的时间，Slurm 作业时限仍生效。','Includes previous active time on resume. Slurm time limits still apply.')}}
        </DurationField>
      </div>
    </details>
  </div>
</template>
<style scoped>
[aria-pressed=true] { background: var(--soft); border-color: var(--accent); color: var(--accent) }
.advice { padding: 14px; border: 1px solid var(--edge); border-radius: 10px; font-size: 13px }
.advice > * + * { margin-top: 10px }
.advice ul { padding-left: 20px; line-height: 1.8 }
.important { color: var(--orange); font-weight: 600 }
output { font-size: 18px; padding: 5px 0 }
</style>
