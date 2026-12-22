<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api, newId } from '../api'
import type { Catalog, Check, CheckReport, ModelCheck, Registrations, ResourceEntry, Settings, Target } from '../api/types'
import { t, time } from '../locales'
import { capabilities, environment, experiments, host, report } from '../stores/workspace'
import { methodKey, methodTitle, controls, effectiveParameters, parameterDefaults } from './methods'
import { blocked, checkLabel, generatorModes, generatorNames, modeName, openForm, returnToSetup, stateText } from '../stores/setup'
import type { SavedForm } from '../stores/setup'
import InstallAssistant from './InstallAssistant.vue'
import GeneratorSetupActions from './GeneratorSetupActions.vue'
import ModelChecklist from './ModelChecklist.vue'
import { defaultModel, modelTitle, namedProfile, preferredProfile } from './modelProfiles'
import type { InstallContext, InstallationPaths } from './installation'
import SlurmSelector from './SlurmSelector.vue'
import { nonempty, probeFlags } from './slurm'
import { confirmProbe, describeGres, probeMessage, probeWarning, syncSlurmPreferences, useSlurm } from '../stores/slurm'
import RegistrationDialog from './RegistrationDialog.vue'
import Icon from './Icon.vue'

const emit = defineEmits<{ select: [directory: string] }>()
const id = environment.value
const url = '/environments/' + id
const caps = capabilities.value!
const core = host.value?.directory || caps.directory
const defaults = host.value?.defaults
const handoff = returnToSetup.value?.environment === id ? returnToSetup.value : undefined
const requested = handoff?.target
returnToSetup.value = undefined
const tab = ref(requested ? 'task' : 'overview')
const category = ref('generators')
const expanded = ref(requested?.generator || '')
const target = reactive<Target>({
  generator: 'airss', mode: 'formula', operation: 'generate', backend: 'symmetrix', device: 'cpu',
  slurm: !!caps.slurm_only || defaults?.execution === 'slurm', gres: '',
  model: Object.keys(caps.models)[0] || '', profile: '', ...requested,
})
const allocation = ref<HTMLElement>()
const catalog = shallowRef<Catalog>()
const saved = shallowRef<Registrations>({ entries: [], interpreters: [] })
const draft = shallowRef<SavedForm>()
const result = shallowRef<CheckReport>()
const node = shallowRef<{ node: string; job: string; checks: Check[]; visible_gpus: number | null }>()
const installer = ref('')
const supplement = ref<InstallContext>()
function addModels(family: string, models: string[]) {
  const entry = saved.value.entries.find(item => item.name === family && item.kind === expanded.value)
  if (!entry) return
  supplement.value = { purpose: 'weights', paths: entry.paths, models, modelDirs: entry.model_dirs }
  installer.value = entry.kind
}
watch(installer, value => { if (!value) supplement.value = undefined })
const register = ref('')
const installation = ref<InstallationPaths>()
const configurationMode = computed(() => {
  if (register.value !== 'model') return register.value === target.generator ? target.mode : ''
  return category.value === 'relaxation' && tab.value === 'overview' && expanded.value || target.backend
})
function configureInstalled(kind: string, paths: InstallationPaths) {
  installer.value = ''
  installation.value = paths
  register.value = kind
}
function closeConfiguration() {
  register.value = ''
  installation.value = undefined
}
const busy = ref(false)
const probing = ref(false)
const error = ref('')
function environmentLabel(name: string) {
  if (name === 'mattergen' || name === 'crystalflow') {
    const recommended = name === 'mattergen' ? '3.10' : '3.11'
    return t('独立环境 · 推荐 Python ', 'Independent · Recommended Python ') + recommended
  }
  return category.value === 'slurm' || category.value === 'gpu' ? t('节点', 'Node') : t('主环境', 'Core environment')
}
const categories = computed(() => [
  { id: 'base', name: t('基础环境', 'Base'), icon: 'layers', items: ['core'] },
  { id: 'generators', name: t('结构生成器', 'Structure generators'), icon: 'viewer', items: ['airss', 'pyxtal', 'tcsp', 'mattergen', 'crystalflow'].filter(k => catalog.value?.generators[k]) },
  { id: 'relaxation', name: t('结构弛豫', 'Relaxation'), icon: 'experiments', items: caps.backends },
  { id: 'slurm', name: 'Slurm', icon: 'environments', items: ['slurm'] },
  { id: 'gpu', name: t('GPU 与运行库', 'GPU & runtime'), icon: 'desktop', items: ['gpu'] },
])
const active = computed(() => categories.value.find(c => c.id === category.value)!)
const items = computed(() => (result.value?.checks || []).map(row => {
  if (row.action !== 'probe') return row
  return node.value?.checks?.find(check => check.component === row.component && check.key === row.key) || row
}))
const required = computed(() => items.value.filter(row => row.required).sort((a, b) => Number(blocked(b)) - Number(blocked(a))))
const issues = computed(() => required.value.filter(blocked))
const requestedModel = computed(() => requested?.generator === target.generator && requested.mode === target.mode
  ? handoff?.modelId : undefined)
const modelId = ref(requestedModel.value || '')
const candidates = computed(() => catalog.value?.profiles.filter(p => p.generator === target.generator && p.mode === target.mode) || [])
const modelIds = computed(() => Object.entries(catalog.value?.generators[target.generator]?.models ?? {})
  .filter(([,spec]) => spec.mode === target.mode).map(([key]) => key))
const profiles = computed(() => candidates.value.filter(p => !modelId.value || p.model_id === modelId.value))
const sharedLists = computed(() => {
  const groups = new Map<string, ModelCheck[]>()
  for (const p of catalog.value?.profiles ?? []) {
    if (p.generator !== expanded.value || !p.shared_name || !p.model_id || !p.model_status) continue
    if (!groups.has(p.shared_name)) groups.set(p.shared_name, [])
    groups.get(p.shared_name)!.push({ model_id: p.model_id, mode: p.mode, status: p.model_status, reason: p.reason })
  }
  return [...groups]
})
function profileLabel(key: string) {
  return namedProfile(catalog.value?.profiles ?? [], key)?.shared_name ?? key
}
const modes = computed(() => catalog.value?.generators[target.generator]?.modes || [])
const usesProfile = computed(() => !['airss', 'pyxtal'].includes(target.generator) || profiles.value.length > 0)
const gpu = computed(() => target.operation !== 'replay' &&
  (catalog.value?.generators[target.generator]?.external ?? ['mattergen','crystalflow'].includes(target.generator)) ||
  target.operation !== 'generate' && target.device === 'cuda')
const resources = useSlurm(host.value!, () => capabilities.value, () => target.slurm, () => gpu.value,
  undefined, handoff?.scheduler)
const probeOptions = computed(() => probeFlags(resources.fields))
const nodeWarning = computed(() => node.value && probeWarning(probeOptions.value, node.value.visible_gpus))
const nodeChecks = computed(() => node.value?.checks?.filter(r => r.state !== 'unknown' || r.group === 'gpu' && r.action !== 'diagnose'))
watch(() => target.slurm ? String(resources.fields.gres) : '', gres => { target.gres = gres }, { immediate: true, flush: 'sync' })
const selectedRun = ref('')
const sources = computed(() => experiments.value.filter(e => !e.task_run && e.state?.tasks.length))
const status = computed(() => Object.fromEntries(categories.value.flatMap(g => g.items.map(k => [k, summary(k)]))))
function rows(name: string) { return items.value.filter(r => r.component === name) }
function detailRows(name: string) {
  // The summary and setup choices already cover an empty generator profile.
  return rows(name).filter(r => {
    if (r.profile && r.group === 'generators' && r.profile !== target.profile &&
      namedProfile(catalog.value?.profiles ?? [], r.profile)?.shared_name) return false
    return r.key !== 'profile' || r.state !== 'unregistered' || selection(r)
  })
}
function summary(name: string) {
  const all = rows(name)
  const missing = all.find(blocked)
  if (missing) return { state: 'blocked', text: checkLabel(missing) + ' · ' + checkState(missing) }
  const models = catalog.value?.profiles.filter(p => p.generator === name && p.shared_name) ?? []
  if (models.length && !all.some(r => r.required && r.state !== 'ready')) {
    const count = new Set(models.filter(p => p.available).map(p => p.model_id)).size
    const total = new Set(models.map(p => p.model_id)).size
    return { state: count ? 'ready' : 'missing', text: t('已识别模型', 'Verified models') + ' · ' + count + ' / ' + total }
  }
  // A usable registration is enough. Do not penalize other optional models.
  const relevant = all.filter(r => !['airss.pl', 'srun'].includes(r.key) && (r.key !== 'symmetrix-xl' || r.required))
  const fixed = relevant.filter(r => !r.profile)
  const groups = [...new Set(relevant.map(r => r.profile).filter(Boolean))]
  const choices = groups.map(k => relevant.filter(r => r.profile === k))
  const healthy = (list: Check[]) => list.every(r => r.state === 'ready')
  const current = choices.find(list => list.some(r => r.required)) || choices.find(healthy) || choices[0] || []
  const problem = [...fixed, ...current].find(r => ['missing', 'unregistered'].includes(r.state)) || [...fixed, ...current].find(r => r.state === 'unknown')
  if (problem) return { state: problem.state, text: (problem.key === 'profile' ? '' : checkLabel(problem) + ' · ') + stateText(problem) }
  return all.length ? { state: 'ready', text: t('检查通过', 'Ready') } : { state: 'unknown', text: '—' }
}
function groupStatus(group: typeof categories.value[number]) {
  if (!result.value) return '—'
  const good = group.items.filter(k => status.value[k]?.state === 'ready').length
  if (group.items.length > 1) return good + '/' + group.items.length + ' ' + t('可用', 'ready')
  return status.value[group.items[0]]?.text || '—'
}
function chooseProfile(family?: string) {
  const previous = namedProfile(catalog.value?.profiles ?? [], target.profile)
  target.profile = preferredProfile(profiles.value, family ?? previous?.shared_name)?.name || ''
}
function chooseMode() {
  modelId.value = requestedModel.value || defaultModel(modelIds.value, candidates.value)
  chooseProfile()
}
function chooseGenerator() {
  const choices = catalog.value?.profiles.filter(p => p.generator === target.generator && p.available) ?? []
  target.mode = modes.value.find(mode => choices.some(p => p.mode === mode)) || modes.value[0] || 'formula'
  chooseMode()
}
const profileSelect = ref<HTMLSelectElement>()
const modelSelect = ref<HTMLSelectElement>()
function selection(row: Check) {
  if (row.state !== 'unregistered' || !row.required) return
  if (row.key === 'profile' && profiles.value.some(p => p.available)) return profileSelect.value
  if (row.key === 'model' && Object.keys(capabilities.value?.models || {}).some(key => {
    const backend = capabilities.value?.model_backends?.[key]
    return !backend || backend === target.backend
  })) return modelSelect.value
}
function checkState(row: Check) {
  return selection(row) ? t('未选择', 'Not selected') : stateText(row)
}
function checkHelp(row: Check) {
  if (row.key === 'adapter') return t('通过适配器调用独立环境中的生成器。', 'The adapter runs the generator in its dedicated environment.')
  if (row.key === 'gres') return t('工作台根据你的选择生成 Slurm 资源申请（GRES）。', 'Your choices set the Slurm resource request (GRES).')
  if (row.key === 'nvidia-smi' && row.action === 'probe') return t('登录节点无法确认计算节点的显卡。', 'The login node cannot verify GPUs on a compute node.')
  return ''
}
function showAction(row: Check) {
  if (row.state === 'ready') return false
  if (selection(row)) return true
  if (row.action === 'register') return row.group === 'relaxation' && tab.value === 'task'
  return !(generatorModes[row.component] && row.action === 'install')
}
function actionText(row: Check) {
  if (selection(row)) return t('选择已有配置', 'Select existing')
  if (row.action === 'probe') return t('选择检查资源', 'Choose resources')
  if (row.action === 'register') return t('配置弛豫模型', 'Configure relaxation model')
  if (row.action === 'configure') return t('修改配置', 'Configure')
  if (row.action === 'diagnose') return t('检查软件与依赖', 'Check software and dependencies')
  if (row.component === 'gpu') return t('查看 GPU 检查步骤', 'View GPU check steps')
  if (row.component === 'slurm') return t('查看 Slurm 检查步骤', 'View Slurm check steps')
  return t('查看安装步骤', 'View installation steps')
}
function resolve(row: Check) {
  const select = selection(row)
  if (select) select.focus()
  else if (row.action === 'register') register.value = 'model'
  else if (row.action === 'probe' || row.action === 'configure') {
    tab.value = 'task'
    requestAnimationFrame(() => {
      allocation.value?.scrollIntoView({ block: 'center' })
      allocation.value?.querySelector<HTMLElement>('select,input')?.focus({ preventScroll: true })
    })
  }
  else if (row.action === 'diagnose') {
    if (row.group === 'generators') {
      target.generator = row.component
      target.profile = row.profile
      const chosen = namedProfile(catalog.value?.profiles ?? [], row.profile)
      target.mode = chosen?.mode || 'formula'
      modelId.value = chosen?.model_id || ''
      if (target.operation === 'replay') target.operation = 'generate'
    }
    if (row.key === 'torch.cuda' && row.group === 'gpu') {
      if (target.operation === 'generate') target.operation = 'search'
      if (target.backend === 'ase') target.backend = 'symmetrix'
      target.device = 'cuda'
    }
    tab.value = 'task'
    void inspect(true)
  } else installer.value = row.component
}
let sequence = 0
let timer: ReturnType<typeof setTimeout>
let closed = false
async function inspect(deep = false) {
  clearTimeout(timer)
  const key = ++sequence
  busy.value = true
  error.value = ''
  try {
    const data = await api<CheckReport>(url + '/diagnostics', { target, deep, task_only: tab.value === 'task' })
    if (sequence === key && !closed) result.value = data
  } catch (e) { if (sequence === key) { result.value = undefined; error.value = String(e) } }
  finally { if (sequence === key) busy.value = false }
}
watch([target, tab, modelId], () => {
  sequence++; node.value = undefined; result.value = undefined; busy.value = false
  clearTimeout(timer)
  if (catalog.value) timer = setTimeout(() => inspect(), 180)
}, { flush: 'sync', deep: true })
let probeVersion = 0
watch([probeOptions, capabilities, target, tab, modelId], () => {
  probeVersion++
  node.value = undefined
}, { flush: 'sync', deep: true })
let loadVersion = 0
const scanning = ref(false)
async function load(entry?: ResourceEntry) {
  const version = ++loadVersion
  scanning.value = true
  probeVersion++
  sequence++
  clearTimeout(timer)
  busy.value = false
  result.value = undefined
  node.value = undefined
  try {
    const [info, registered, stored] = await Promise.all([
      api<Catalog>(url + '/generators'), api<Registrations>(url + '/registrations'), api<SavedForm | undefined>(url + '/draft'),
    ])
    if (closed || version !== loadVersion) return
    catalog.value = info
    saved.value = registered
    draft.value = stored
    if (entry?.kind === 'model') {
      target.model = entry.name
      target.backend = entry.mode
      category.value = 'relaxation'
      expanded.value = entry.mode
    } else if (entry) {
      const same = target.generator === entry.kind
      target.generator = entry.kind
      if (entry.mode === 'shared') {
        const found = info.profiles.filter(p => p.shared_name === entry.name && p.available)
        const chosen = found.find(p => same && p.model_id === modelId.value) ??
          found.find(p => same && p.mode === target.mode) ?? found[0]
        if (!requestedModel.value) target.mode = chosen?.mode ?? modes.value[0]
        modelId.value = requestedModel.value || chosen?.model_id || ''
        chooseProfile(entry.name)
      } else {
        target.mode = entry.mode
        modelId.value = namedProfile(candidates.value, entry.name)?.model_id || ''
        target.profile = profiles.value.some(p => p.name === entry.name) ? entry.name : ''
      }
      category.value = 'generators'
      expanded.value = entry.kind
    } else if (modelIds.value.length) {
      const previous = namedProfile(candidates.value, target.profile)
      modelId.value = modelId.value || previous?.model_id || defaultModel(modelIds.value, candidates.value)
      if (previous?.available && previous.model_id === modelId.value) target.profile = previous.name
      else chooseProfile(previous?.shared_name)
    }
    await inspect()
  } catch (e) { if (!closed && version === loadVersion) error.value = String(e) }
  finally { if (version === loadVersion) scanning.value = false }
}
onMounted(() => load())
onBeforeUnmount(() => { closed = true; sequence++; clearTimeout(timer) })
async function recheck(directory?: string) {
  installer.value = ''
  if (directory && directory !== core) {
    emit('select', directory)
    return
  }
  try {
    const fresh = await api<typeof caps>('/capabilities?environment=' + id)
    if (closed || id !== environment.value) return
    capabilities.value = fresh
    await load()
  } catch (e) { if (!closed) report(e) }
}
async function registered(entry: ResourceEntry) {
  closeConfiguration()
  try {
    const fresh = await api<typeof caps>('/capabilities?environment=' + id)
    if (closed || id !== environment.value) return
    capabilities.value = fresh
    ElMessage.success(t('配置已保存', 'Configuration saved'))
    await load(entry)
  } catch (e) { report(e) }
}
function resume() {
  if (!draft.value || id !== environment.value) return
  const form: SavedForm = JSON.parse(JSON.stringify(draft.value))
  const expected = form.settings.generation?.model_id
  const original = namedProfile(candidates.value, form.settings.profile)
  if (form.target.generator === target.generator && form.target.mode === target.mode && target.profile && form.settings.generation &&
    (!expected || expected === modelId.value) && target.profile !== (original?.name ?? form.settings.profile) &&
    confirm(t('草稿使用当前选中的生成器配置？', 'Use the selected generator configuration for the draft?') + ' ' + profileLabel(target.profile))) {
    form.settings.profile = target.profile; form.target.profile = target.profile
  }
  if (form.settings.relaxation.backend === target.backend && target.model && target.model !== form.settings.relaxation.model &&
    confirm(t('草稿使用当前选中的弛豫模型？', 'Use this relaxation model for the draft?') + ' ' + target.model)) {
    form.settings.relaxation.model = target.model; form.target.model = target.model
    if (form.params) form.params.model = target.model
  }
  openForm(form)
}
async function probe() {
  if (probing.value || resources.issue || !target.slurm || !capabilities.value?.tools.srun) return
  const slurm = probeOptions.value
  if (!confirmProbe(slurm)) return
  const version = ++probeVersion
  probing.value = true
  node.value = undefined
  try {
    const result = await api<NonNullable<typeof node.value>>(url + '/probe', { confirmed: true, target, slurm })
    if (!closed && version === probeVersion) {
      node.value = result
    }
    if (id === environment.value) void syncSlurmPreferences(host.value).catch(report)
  } catch (e) { if (!closed && version === probeVersion) report(e) }
  finally { probing.value = false }
}
function trial() {
  const generator = target.generator
  const mode = target.mode
  const info = catalog.value!.generators[generator]
  const profile = profiles.value.find(p => p.name === target.profile)
  const settings: Settings = {
    name: t('单样本试算', 'Sample trial') + ' · ' + t(...methodTitle(target.operation === 'replay' ? 'replay' : methodKey(generator, mode))),
    workers: 1, options: { num_structures: 1, chunk_size: 1 },
    relaxation: target.operation === 'generate' ? {} : { backend: target.backend, device: target.device, model: target.model },
    ...(target.slurm ? { slurm: nonempty(resources.fields) } : {})
  }
  if (target.operation === 'replay') {
    const run = sources.value.find(r => r.id === selectedRun.value)
    if (!run) return
    settings.replay = run.id; settings.formulas = [run.systems[0]]
  } else if (generator === 'airss') {
    if (profile?.seed) settings.profile = profile.name
    settings.formulas = ['Si']; settings.seed = profile?.seed || '#NFORM=1\n#SYMMOPS=1\n#VARVOL=20\n#MINSEP=1.5\n'
  } else {
    const model = profile?.model_id
    const spec = model && info.models?.[model]
    const parameters = effectiveParameters({ ...parameterDefaults(controls(info, mode, model)), ...profile?.parameters })
    settings.generation = { name: generator, mode, parameters, ...(model ? {model_id: model} : {}) }
    if (target.profile) settings.profile = target.profile
    if (info.external || profile?.kind === 'task') settings.generation.tasks = profile?.tasks?.length ? profile.tasks.slice(0, 1) : [
      { task_id: 'trial', generation_mode: mode, conditions: spec && mode === 'property'
        ? Object.fromEntries(spec.conditions.map(rule => [rule.key, rule.example])) : mode === 'formula' ? { formula: 'Na4Cl4' } : mode === 'chemical_system' ? { elements: ['Li', 'O'] } : {} },
    ]
    else settings.formulas = ['NaCl']
  }
  openForm({ uid: newId(), target, settings, flowVersion: 2, step: 1, storage: '', formulas: settings.formulas?.join('\n') || '' }, true)
}
</script>
<template>
  <div class="setup-panel stack" data-test="environment-checks">
    <div class="row wrap setup-header">
      <i class="dot live"/><b>{{host?.name}}</b><span>{{host?.kind==='ssh'?'SSH · ':''}}{{result?.node}}</span>
      <span>Core {{caps.core}} · Python {{caps.python}}</span>
      <code v-if="caps.directory">{{caps.directory}}</code>
      <span class="grow"/><small v-if="result">{{time(result.timestamp)}}</small>
      <button class="button" :disabled="busy" @click="recheck()"><Icon name="refresh" :class="{spin:busy}"/>{{t('重新检查','Recheck')}}</button>
      <button class="button primary" @click="installer='core'"><Icon name="download"/>{{t('安装助手','Installation assistant')}}</button>
    </div>
    <div class="row wrap" v-if="draft">
      <button class="link" @click="resume"><Icon name="back"/>{{t('返回实验草稿','Return to draft')}} · {{draft.settings.name}}</button>
    </div>
    <div class="setup-tabs">
      <button :aria-pressed="tab==='overview'" @click="tab='overview'">{{t('分类总览','Overview by category')}}</button>
      <button :aria-pressed="tab==='task'" @click="tab='task'">{{t('按任务检查','Check by task')}}</button>
    </div>
    <div v-if="error" role="alert" class="notice error">{{error}}</div>
    <div v-if="catalog" class="row wrap task-target">
      <label v-if="target.operation!=='replay'">{{t('目标生成器','Target generator')}}
        <select v-model="target.generator" @change="chooseGenerator" data-test="target-generator">
          <option v-for="(_,key) in catalog.generators" :key="key" :value="key">{{generatorNames[key]}}</option>
        </select>
      </label>
      <label v-if="target.operation!=='replay' && modes.length>1">{{t('生成模式','Generation mode')}}<select v-model="target.mode" @change="chooseMode">
        <option v-for="mode in modes" :key="mode" :value="mode">{{modeName(target.generator,mode)}}</option></select></label>
      <label v-if="target.operation!=='replay' && modelIds.length>1">{{t('目标模型','Target model')}}
        <select v-model="modelId" data-test="check-model" @change="chooseProfile()">
          <option v-for="key in modelIds" :key="key" :value="key">{{t(...modelTitle(key))}}{{candidates.some(p=>p.available && p.model_id===key)?'':t(' · 不可用',' · Unavailable')}}</option>
        </select>
      </label>
      <label v-if="target.operation!=='replay' && usesProfile">{{t('生成器配置','Generator configuration')}}<select ref="profileSelect" v-model="target.profile">
        <option value="">{{t('未选择','None selected')}}</option>
        <option v-for="p in profiles" :key="p.name" :value="p.name" :disabled="!p.available">{{p.shared_name || p.name}}</option></select><small v-if="modelId">{{modelId}}</small></label>
      <label>{{t('计算方式','Operation')}}<select v-model="target.operation">
        <option value="generate">{{t('纯生成','Generation only')}}</option>
        <option value="search">{{t('生成后弛豫','Generate and relax')}}</option>
        <option value="replay">{{t('已有候选弛豫','Replay and relax')}}</option>
      </select></label>
      <template v-if="target.operation!=='generate'">
        <label>{{t('弛豫后端','Backend')}}<select v-model="target.backend"><option v-for="b in caps.backends" :key="b">{{b}}</option></select></label>
        <label>{{t('弛豫模型','Model')}}<select ref="modelSelect" v-model="target.model"><option value="">—</option><option v-for="(_,m) in capabilities?.models" :key="m" :value="m" :disabled="!!capabilities?.model_backends?.[m] && capabilities?.model_backends[m]!==target.backend">{{m}} {{capabilities?.model_backends?.[m]}}</option></select></label>
        <label>{{t('弛豫设备','Relaxation device')}}<select v-model="target.device"><option value="cpu">CPU</option><option value="cuda" :disabled="target.backend==='ase'">GPU</option></select></label>
      </template>
      <label>{{t('执行方式','Execution')}}<select v-model="target.slurm"><option :value="false" :disabled="caps.slurm_only">{{t('直接计算','Direct')}}</option><option :value="true">Slurm</option></select></label>
    </div>
    <template v-if="tab==='overview'">
      <div class="category-grid">
        <button v-for="group in categories" :key="group.id" class="card" :aria-pressed="category===group.id" @click="category=group.id;expanded=group.id==='generators'?target.generator:''">
          <Icon :name="group.icon" :size="22"/><b>{{group.name}}</b>
          <span :class="{blocked:group.items.some(k=>status[k]?.state==='blocked'),ready:group.items.every(k=>status[k]?.state==='ready')}">{{groupStatus(group)}}<span v-if="group.items.length>1&&group.items.some(k=>['missing','blocked','unregistered'].includes(status[k]?.state))"> · {{t('有缺项','Gaps')}}</span></span>
        </button>
      </div>
      <section class="card">
        <div class="card-head wrap"><h2>{{active.name}}</h2><span class="grow"/>
          <button v-if="category==='relaxation'" class="button small" @click="register='model'">
            <Icon name="plus"/>{{t('配置弛豫模型','Configure relaxation model')}}</button>
        </div>
        <div v-for="name in active.items" :key="name" class="setup-component">
          <button class="setup-summary" :aria-expanded="expanded===name" @click="expanded=expanded===name?'':name">
            <Icon :name="expanded===name?'down':'arrow'"/><b>{{generatorNames[name]}}</b>
            <span class="muted">{{environmentLabel(name)}}</span>
            <span class="setup-state" :class="status[name]?.state">{{status[name]?.text}}</span>
            <span class="link">{{t('详情','Details')}}</span>
          </button>
          <div v-if="expanded===name" class="checks-table">
            <GeneratorSetupActions v-if="generatorModes[name]" :generator="name" :shared="saved.shared_profiles" :discovery="saved.generator_project_discovery" @configure="register=name" @install="installer=name"/>
            <ModelChecklist v-for="[family,models] in sharedLists" :key="family" :name="family" :models="models" :busy="scanning"
              :kind="saved.generator_project_discovery ? name : undefined" @refresh="load()" @repair="addModels(family,$event)"/>
            <div v-for="(r,i) in detailRows(name)" :key="i" class="check-row">
              <span><b>{{checkLabel(r)}}</b><small v-if="r.profile">{{profileLabel(r.profile)}} · {{r.environment==='core'?t('主环境','Core'):t('独立环境','Independent')}}</small>
                <small v-if="checkHelp(r)">{{checkHelp(r)}}</small></span>
              <code :title="r.key==='gres'?r.value:undefined">{{r.key==='gres'&&r.value?describeGres(r.value):r.value||'—'}}<small v-if="r.expected && r.key!=='gres'">{{t('要求','Expected')}} {{r.expected}}</small></code>
              <span class="setup-state" :class="blocked(r)?'blocked':r.state">{{checkState(r)}}</span>
              <button class="link" v-if="showAction(r)" @click="resolve(r)">{{actionText(r)}}</button>
            </div>
          </div>
        </div>
      </section>
    </template>
    <section v-else class="card padded">
      <div class="row wrap">
        <h2 v-if="result">{{issues.length?t('阻止提交的缺项','Blocking checks')+' · '+issues.length:t('未发现阻止项','No known blockers')}}</h2>
        <span class="grow"/><button class="button" :disabled="busy" @click="inspect(true)">{{t('检查软件与依赖','Check software and dependencies')}}</button>
      </div>
      <p class="muted space">{{result?.deep?t('软件与依赖检查完成。请查看下方各项结果。','Software checks complete. Review the results below.'):t('检查 Python 环境、生成器连接组件、源码和模型文件。无需申请计算节点。','Check Python, the generator connector, source code and model files without allocating a compute node.')}}</p>
      <div class="check-row" v-for="(row,i) in required" :key="i">
        <span><b>{{checkLabel(row)}}</b><small>{{profileLabel(row.profile)||generatorNames[row.component]}}</small>
          <small v-if="checkHelp(row)">{{checkHelp(row)}}</small></span>
        <code :title="row.key==='gres'?row.value:undefined">{{row.key==='gres'&&row.value?describeGres(row.value):row.value||'—'}}<small v-if="row.expected && row.key!=='gres'">{{t('要求','Expected')}} {{row.expected}}</small></code>
        <span class="setup-state" :class="blocked(row)?'blocked':row.state">{{checkState(row)}}</span>
        <button class="link" v-if="showAction(row)" @click="resolve(row)">{{actionText(row)}}</button>
      </div>
      <section v-if="target.slurm" ref="allocation" class="node-allocation">
        <h3>{{t('计算节点检查','Compute node check')}}</h3>
        <SlurmSelector :form="resources"/>
        <div class="row wrap notice">
          <span class="grow">{{probeMessage(probeOptions)}}</span>
          <button class="button" :disabled="probing || !!resources.issue || !capabilities?.tools.srun" @click="probe">
            {{probing?t('正在检查…','Checking…'):t('申请并检查计算节点','Request and check compute node')}}
          </button>
        </div>
        <small v-if="!capabilities?.tools.srun">{{t('未找到 srun，暂时无法申请计算节点检查。','The srun command is unavailable for node checks.')}}</small>
        <div v-if="node" role="status" class="notice wrap space" data-test="node-check-result">
          <b>{{node.node}} · {{t('作业','Job')}} {{node.job}}</b>
          <span v-if="gpu">{{t('可见 GPU','Visible GPUs')}} {{node.visible_gpus??t('未确认','Unknown')}}</span>
          <span v-if="nodeWarning" class="missing">{{nodeWarning}}</span>
          <span v-for="r in nodeChecks" :key="r.component+r.key" :class="{missing:blocked(r)}">{{checkLabel(r)}} · {{checkState(r)}}</span>
        </div>
      </section>
      <GeneratorSetupActions v-if="target.operation!=='replay' && generatorModes[target.generator]" :generator="target.generator" :shared="saved.shared_profiles" :discovery="saved.generator_project_discovery"
        @configure="register=target.generator" @install="installer=target.generator"/>
      <div class="row wrap section-title">
        <label v-if="target.operation==='replay'">{{t('候选来源','Candidate source')}}<select v-model="selectedRun"><option value="">—</option><option v-for="r in sources" :key="r.id" :value="r.id">{{r.name}}</option></select></label>
        <button class="button primary" :disabled="!catalog||!result||busy||!!resources.issue||!!issues.length||(target.operation==='replay'&&!selectedRun)" @click="trial">{{t('准备单样本试算','Prepare one-sample trial')}}</button>
        <small>{{t('打开只尝试一个样本的独立实验，确认提交后才运行。','Open a separate experiment for one attempt. It runs only after you confirm submission.')}}</small>
      </div>
    </section>
  </div>
  <InstallAssistant v-if="installer" :initial-model="requestedModel" :machine="host?.host||host?.name||'Linux'" :feature="installer" :directory="core" :paths="saved.interpreters" :checks="items"
    :environment="saved.generator_project_discovery ? id : undefined" :context="supplement" :profiles="saved.entries"
    @close="installer=''" @recheck="recheck" @configure="configureInstalled"/>
  <RegistrationDialog v-if="register" :initial-model="modelId || requestedModel" :kind="register" :saved="saved" :environment="id"
    :machine="host?.host||host?.name||'Linux'" :directory="core" :mode="configurationMode" :installation="installation" @saved="registered" @close="closeConfiguration"/>
</template>
