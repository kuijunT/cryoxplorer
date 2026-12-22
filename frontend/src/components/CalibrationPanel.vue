<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { api, newId, query } from '../api'
import type { Calibration, Settings, TrialResults } from '../api/types'
import { bytes, t } from '../locales'

const props = defineProps<{
  request: { environment: string; settings: Settings; storage?: string }
  systems: number; problem: string; busy: boolean; beforeStart: () => Promise<boolean>
}>()
const id = defineModel<string>('id', { required: true })
const accepted = defineModel<string>('accepted', { required: true })
const pending = defineModel<boolean>('pending', { required: true })
const emit = defineEmits<{ review: [] }>()
const minutes = ref(10)
const reuse = ref(true)
const state = shallowRef<Calibration>()
const rows = shallowRef<TrialResults['results']>({})
const error = ref('')
const changing = ref(false)
const retry = ref(false)
const loaded = ref(false)
const recovery = ref('')
const limits = computed(() => props.request.settings.optimization!)
const widths = computed(() => [1, 2, 4].filter(n => n <= limits.value.cpu_budget))
const data = computed(() => ({
  ...props.request, settings: { ...props.request.settings, optimization: {
    cpu_budget: limits.value.cpu_budget, gpu_budget: limits.value.gpu_budget,
  } },
}))
const signature = computed(() => JSON.stringify(data.value.settings))
const original = defineModel<string>('original', { required: true })
const changed = computed(() => !!original.value && signature.value !== original.value)
const labels = computed(() => ({
  PENDING: t('等待资源','Queued'), RUNNING: t('正在试算','Running'), DONE: t('试算结束','Finished'),
  BUDGET: t('已达总时限','Budget reached'), CANCELLED: t('已取消','Cancelled'), FAILED: t('试算失败','Failed'),
}))
const validMinutes = computed(() => Number.isInteger(minutes.value) && minutes.value >= 1 && minutes.value <= 1440)
const reasons = computed<Record<string,string>>(() => ({
  scientific_mismatch: t('不同线程的计算结果超出容差','Results outside tolerance'),
  warmup_mismatch: t('与预热结果不一致','Results differ from warm-up'),
  unequal_warmup: t('缓存预热状态不一致','Unequal cache warm-up'),
  budget: t('试算时间不足','Time limit reached'),
  cancelled: t('已取消','Cancelled'),
  invalid_candidate: t('初始结构无效','Invalid initial structure'),
  input_changed: t('输入结构已更改','Input changed'),
  model_changed: t('模型已更改','Model changed'),
  model_or_versions_changed: t('模型或软件版本已更改','Model or software version changed'),
  submission_failed: t('提交失败，请检查资源设置','Submission failed. Check resources.'),
  worker_exited: t('试算进程提前退出','Worker exited early'),
  worker_failed: t('试算进程失败','Worker failed'),
  trial_failed: t('结构试算失败','Trial failed'),
}))
const disabled = computed(() => props.busy || changing.value || pending.value || !!props.problem)
let timer: number | undefined
let serial = 0

function reset() {
  window.clearTimeout(timer)
  serial++
  pending.value = false
  accepted.value = ''
  id.value = ''
  state.value = undefined
  rows.value = {}
  error.value = ''
  original.value = ''
  loaded.value = false
  retry.value = false
}
watch(changed, value => {
  if (!id.value) return
  if (value) accepted.value = ''
  else if (state.value && ['DONE', 'BUDGET'].includes(state.value.status)) accepted.value = id.value
})

async function details() {
  const key = serial
  const result: TrialResults['results'] = {}
  const environment = props.request.environment
  let more = true
  try {
    while (more) {
      const before = Object.keys(result).length
      const page = await api<TrialResults>(`/calibrations/${id.value}/results` + query({ environment, offset: Object.keys(result).length }))
      if (key !== serial) return
      Object.assign(result, page.results)
      more = page.more
      if (more && Object.keys(result).length === before) throw Error(t('试算分页未前进，请重查。','Calibration results did not advance. Retry.'))
    }
    rows.value = result
    loaded.value = true
  } catch (e) { if (key === serial) error.value = String(e) }
}

async function refresh() {
  window.clearTimeout(timer)
  const key = ++serial
  const environment = props.request.environment
  try {
    const current = await api<Calibration>(`/calibrations/${id.value}/status` + query({ environment }))
    if (key !== serial || current.id !== id.value) return
    state.value = current
    error.value = ''
    retry.value = false
    pending.value = ['PENDING', 'RUNNING'].includes(current.status)
    if (pending.value) timer = window.setTimeout(refresh, current.status === 'PENDING' ? 10000 : 2500)
    else if (['DONE', 'BUDGET'].includes(current.status)) {
      if (!changed.value) accepted.value = id.value
      await details()
    }
  } catch (e) {
    if (key !== serial) return
    error.value = String(e)
    retry.value = true
  }
}
async function start() {
  if (disabled.value || !validMinutes.value || !(await props.beforeStart())) return
  reset()
  original.value = signature.value
  pending.value = true
  changing.value = true
  const uid = newId()
  id.value = uid
  const key = serial
  try {
    const result = await api<Calibration>('/calibrations', {
      ...data.value, id: uid, seconds: minutes.value * 60, reuse: reuse.value,
    })
    if (key !== serial) return
    state.value = result
    await refresh()
  } catch (e) {
    if (key !== serial) return
    error.value = String(e)
    retry.value = true
  } finally { changing.value = false }
}
async function cancel() {
  if (!id.value || changing.value) return
  const key = ++serial
  window.clearTimeout(timer)
  changing.value = true
  try {
    await api(`/calibrations/${id.value}/cancel` + query({ environment: props.request.environment }), {})
    if (key === serial) await refresh()
  } catch (e) {
    if (key === serial) { error.value = String(e); retry.value = true }
  } finally { changing.value = false }
}
function resume() {
  if (!/^[0-9a-f]{32}$/.test(recovery.value)) return
  reset()
  id.value = recovery.value
  original.value = signature.value
  pending.value = true
  void nextTick(refresh)
}
if (id.value) {
  if (!original.value) original.value = signature.value
  if (changed.value) accepted.value = ''
  pending.value = true
  void nextTick(refresh)
}
onBeforeUnmount(() => { serial++; window.clearTimeout(timer) })
</script>
<template>
  <section class="calibration space" data-test="calibration">
    <div class="row">
      <h3>{{t('计算效率试算','Performance calibration')}}</h3>
      <span class="grow"></span>
      <span class="muted">{{t('可选 · 用量单列','Optional · usage tracked separately')}}</span>
    </div>
    <p>{{t('每个体系选取 1 个初始结构，用同一个结构对比不同线程数。试算结果单独保存，不进入正式搜索和排名。','Compare thread counts on one identical starting structure per system. Trial structures stay outside the experiment and rankings.')}}</p>
    <div class="figures">
      <div><small>{{t('研究体系','Systems')}}</small><strong>{{systems}}</strong></div>
      <div><small>{{t('对照线程数','CPU threads tested')}}</small><strong>{{widths.join(' / ')}}</strong></div>
      <div><small>{{t('试算设备','Trial device')}}</small><strong>{{limits.gpu_budget ? '1 GPU' : 'CPU'}}</strong></div>
      <label>{{t('整批总时限（分钟）','Total minutes')}}
        <input type="number" v-model.number="minutes" min="1" max="1440" form="optional-calibration" :disabled="pending" data-test="calibration-time">
      </label>
    </div>
    <div class="row">
      <label class="check-line"><input type="checkbox" v-model="reuse" :disabled="pending">{{t('复用相同条件下的试算记录','Reuse matching measurements')}}</label>
    </div>
    <small>{{t('预热计入试算时限，排队另计。未完成对照的体系从单线程开始。','Warm-up counts toward the limit. Queue time is separate. Unmeasured systems start with one thread.')}}</small>
    <small v-if="!validMinutes && !pending" role="alert">{{t('试算时限为 1 到 1440 的整数分钟，也可以跳过试算。','Enter 1–1440 whole minutes or skip calibration.')}}</small>
    <div v-if="state" class="readings" role="status">
      <div class="row">
        <b>{{state.cancelling && pending ? t('正在取消','Cancelling') : labels[state.status]}}</b><span class="grow"></span>
        <span>{{t('有效推荐','Recommendations')}} {{state.completed}} / {{state.total}}</span>
      </div>
      <progress :max="state.total" :value="state.examined"></progress>
      <p v-if="state.job_id">Slurm {{state.job_id}} · {{state.node || '—'}} · {{t('排队','Queue')}} {{state.queue_seconds.toFixed(1)}} s</p>
      <p>{{state.elapsed.toFixed(1)}} / {{state.seconds}} s · {{state.cpus}} CPU · {{(state.allocated_cpu_hours ?? state.cpu_hours).toFixed(4)}} {{t('核时','core-h')}}
        <template v-if="state.gpus"> · {{(state.allocated_gpu_hours ?? state.gpu_hours).toFixed(4)}} GPU-h · {{t('峰值显存','Peak VRAM')}} {{bytes(state.vram_bytes)}}</template>
        <template v-if="state.billing_pending"> · {{t('暂估，等待 Slurm 结算','Estimate pending Slurm accounting')}}</template>
      </p>
      <p v-if="!pending && state.completed < state.total">
        {{state.total - state.completed}} {{t('个体系未获得有效推荐，将从单线程开始。','systems without a valid recommendation will start with one thread.')}}
      </p>
      <p class="muted" v-if="state.reason">{{reasons[state.reason] || state.reason}}</p>
      <details v-if="loaded && Object.keys(rows).length">
        <summary>{{t('查看各体系推荐配置','Show recommendations')}}</summary>
        <div class="table-scroll limited"><table>
          <thead><tr><th>{{t('体系','System')}}</th><th>{{t('原子','Atoms')}}</th><th>{{t('推荐线程','Threads')}}</th>
            <th>{{t('单结构最快','Fastest single')}}</th><th>{{t('预热 (s)','Warm-up (s)')}}</th><th>{{t('各线程耗时 (s)','Seconds by thread count')}}</th></tr></thead>
          <tbody><tr v-for="(row, key) in rows" :key="key">
            <td>{{key}} <small v-if="row.source==='history'">{{t('历史','History')}}</small></td><td>{{row.atoms ?? '—'}}</td>
            <td>{{row.threads}}</td><td>{{row.fastest ?? '—'}}</td><td>{{row.warmup_seconds?.toFixed(2) ?? '—'}}</td>
            <td>{{row.measurements?.map(m => m.threads+' × CPU · '+m.seconds.toFixed(2)).join(' / ') || (row.reason && (reasons[row.reason] || row.reason))}}</td>
          </tr></tbody>
        </table></div>
        <small>{{t('推荐线程按总资源可并行处理的结构数选择。单结构最快的配置只在有空余核时优先使用。','Recommendations favour throughput within the budget. The first worker can use the fastest setting when spare CPUs are available.')}}</small>
      </details>
    </div>
    <small v-if="id">{{t('试算编号','Calibration ID')}} <code>{{id}}</code></small>
    <p v-if="error" class="notice error" role="alert">{{error}}</p>
    <p v-if="changed" class="notice warn">{{t('配置已更改，这次试算结果不会用于提交。','Settings changed. This trial will be excluded.')}}</p>
    <div class="row actions">
      <button v-if="retry" class="button small" type="button" :disabled="changing" @click="refresh">{{t('按原编号重查','Check again')}}</button>
      <button v-if="pending" class="button small danger" type="button" :disabled="changing || state?.cancelling" @click="cancel">{{t('取消试算','Cancel calibration')}}</button>
      <button v-if="retry && !state" class="button small" type="button" @click="reset">{{t('解除关联，不停止远端作业','Detach and leave the remote job running')}}</button>
      <template v-if="!pending">
        <button v-if="accepted" class="button primary small" type="button" :disabled="disabled" @click="emit('review')" data-test="calibration-use">
          {{state?.completed ? t('采用推荐，检查参数','Review with recommendations') : t('使用保守配置，检查参数','Review with defaults')}}
        </button>
        <button class="button small" :class="{primary:!accepted}" type="button" :disabled="disabled || !validMinutes" @click="start" data-test="calibration-start">
          {{id?t('重新试算','Run again'):t('开始试算','Start calibration')}}
        </button>
        <button class="button small" type="button" :disabled="disabled" @click="reset(); emit('review')" data-test="calibration-skip">
          {{accepted?t('不使用推荐，直接核对','Review without recommendations'):t('跳过试算，检查参数','Skip to review')}}
        </button>
      </template>
    </div>
    <details v-if="!pending && !accepted">
      <summary>{{t('通过编号恢复试算','Recover by calibration ID')}}</summary>
      <div class="row"><input v-model.trim="recovery" maxlength="32" :aria-label="t('试算编号','Calibration ID')">
        <button type="button" class="button small" :disabled="!/^[0-9a-f]{32}$/.test(recovery)" @click="resume">{{t('查询','Look up')}}</button></div>
    </details>
  </section>
</template>
<style scoped>
.calibration { display: grid; gap: 12px; padding: 18px; border: 1px solid var(--edge); border-radius: 10px }
.calibration h3, .calibration p { margin: 0 }
.calibration p { color: var(--text); font-size: 13px; line-height: 1.65 }
.figures { display: grid; grid-template-columns: repeat(auto-fit, minmax(125px, 1fr)); gap: 14px; align-items: start }
.figures strong { display: block; margin-top: 8px; font-size: 19px; font-weight: 520; color: var(--ink) }
.calibration .check-line { display:flex; flex-direction:row; gap:8px; align-items:center; font-size:13px }
.check-line input { width: 15px; height: 15px; accent-color: var(--accent) }
.readings { background: var(--tint); border-radius: 7px; padding: 14px; font-variant-numeric: tabular-nums }
.readings progress { display:block; width:100%; height:6px; margin:10px 0; accent-color:var(--accent) }
.readings details { margin-top: 8px }
.calibration .actions { flex-wrap: wrap }
.calibration code { overflow-wrap:anywhere }
</style>
