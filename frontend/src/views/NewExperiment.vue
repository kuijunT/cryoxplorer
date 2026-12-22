<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { ElDialog, ElMessage, ElSwitch } from 'element-plus'
import { api, ApiError, newId } from '../api'
import type { Catalog, CheckReport, Experiment, Generation, NodeSnapshot, Plan, Settings, StorageInfo, Target } from '../api/types'
import { bytes, label, num, t } from '../locales'
import { capabilities, config, connected, demo, desktopSsh, draft, environment, experiments, failure, go, host, initialMethod, loadList, report } from '../stores/workspace'
import { useSlurm, syncSlurmPreferences, probeMessage, probeWarning, confirmProbe, describeGres } from '../stores/slurm'
import { nonempty, probeFlags } from '../components/slurm'
import SlurmSelector from '../components/SlurmSelector.vue'
import ResourceControls from '../components/ResourceControls.vue'
import DurationField from '../components/DurationField.vue'
import CalibrationPanel from '../components/CalibrationPanel.vue'
import AutomaticSummary from '../components/AutomaticSummary.vue'
import ResourceNode from '../components/ResourceNode.vue'
import ResourceSummary from '../components/ResourceSummary.vue'
import { experimentField } from '../components/experimentFields'
import { cpuLimit, estimateResources, resourceProblem, type ResourceFields } from '../components/resourcePlan'
import SeedEditor from '../components/SeedEditor.vue'
import { seedFields, seedValues } from '../components/seed'
import StoragePicker from '../components/StoragePicker.vue'
import Icon from '../components/Icon.vue'

import GeneratorParameters from '../components/GeneratorParameters.vue'
import MethodMenu from '../components/MethodMenu.vue'
import ApplyTemplate from '../components/ApplyTemplate.vue'
import { controls, effectiveParameters, keyOf, methodByKey, methodKey, methods, methodTitle, orderedFields, parameterDefaults, restoredParameters, restoreStep, templateMethod } from '../components/methods'
import { displayValue, parameterLabel, quantityName, quantityTotal, targetLabel } from '../components/parameterText'
import PropertyTasks from '../components/PropertyTasks.vue'
import TargetSummary from '../components/TargetSummary.vue'
import { invalidTarget, validTaskId } from '../components/targets'
import { defaultModel, modelTitle, namedProfile, preferredProfile } from '../components/modelProfiles'
import TaskEditor from '../components/TaskEditor.vue'
import { blocked, checkLabel, editTasks, generatorNames, openedForm, returnToSetup, taskRows } from '../stores/setup'
import type { SavedForm, TaskRow } from '../stores/setup'

const resume = openedForm.value?.environment===environment.value?openedForm.value:undefined
openedForm.value=undefined
const trial=resume?.trial??false
const stored=resume?.form
const source = stored?.settings??draft.value
const id=environment.value
const url='/environments/'+id
const caps = capabilities.value
type Drawer = 'generation' | 'relaxation' | 'resources' | 'storage'
const drawer = ref<Drawer | null>(restoreStep(stored) === 2 ? 'resources' : null)
const form = ref<HTMLFormElement>()
const drawers = computed(() => ({
  generation: t('生成参数', 'Generation parameters'),
  relaxation: t('结构弛豫', 'Relaxation'),
  resources: t('计算资源', 'Compute resources'),
  storage: t('保存位置', 'Save location'),
}))
const narrow = window.matchMedia('(max-width: 1199px)')
const compact = ref(narrow.matches)
const overlay = computed(() => compact.value && !!drawer.value)
function resize() { compact.value = narrow.matches }
const dirty = ref(false)
const leaving = ref(false)
let proceed: (() => void) | undefined
function requestLeave(action: () => void) {
  if (busy.value) return
  if (!dirty.value) return action()
  proceed = action
  leaving.value = true
}
async function leave(save: boolean) {
  if (busy.value || (save && !(await saveDraft()))) return
  leaving.value = false
  proceed?.()
}
function beforeUnload(event: BeforeUnloadEvent) {
  if (dirty.value) {
    event.preventDefault()
    event.returnValue = true
  }
}
onMounted(() => {
  narrow.addEventListener('change', resize)
  window.addEventListener('beforeunload', beforeUnload)
})
onBeforeUnmount(() => {
  narrow.removeEventListener('change', resize)
  window.removeEventListener('beforeunload', beforeUnload)
})
defineExpose({ requestLeave, overlay })
const requested = initialMethod.value
initialMethod.value = ''
const plan = shallowRef<Plan>()
const busy = ref(false)
const storage = ref(stored?.storage??'')
const customStorage = !demo.value && caps?.features?.includes('storage')
const picker = ref<InstanceType<typeof StoragePicker>>()
const destination = shallowRef<StorageInfo>()
const generatedSelection = !!source?.stage && experiments.value.find(e=>e.id===source.replay)?.mode==='generate'
const suffix = source?.stage ? (generatedSelection ? t(' 重放', ' replay') : t(' 再弛豫', ' refinement')) : t(' 副本', ' copy')
const name = ref(stored?stored.settings.name:source?.name ? source.name + suffix : '')
const formulas = ref(stored?.formulas??source?.formulas?.join('\n')??'')
const seed = ref(stored?.seed??source?.seed ?? caps?.seed ?? '')
const seedDraft = ref<SavedForm['seedDraft']>(stored?.seedDraft)
const profile = ref(source?.profile || '')
const replay = ref(source?.replay || '')
const replaying = ref(!!source?.replay || stored?.target?.operation === 'replay')
const modern=!!caps?.features?.includes('generator_forms')&&!demo.value
const canSaveDraft = computed(() => modern && !trial && !host.value?.temporary && !unresolved.value)
const catalog=shallowRef<Catalog>()
const loadingCatalog = ref(false)
const waitingForCatalog = computed(() => modern && !catalog.value)
const checks=shallowRef<CheckReport>()
const method=ref(source?.generation?.name??caps?.profiles.find(p=>p.name===profile.value)?.generator??'airss')
const mode=ref(source?.generation?.mode ?? source?.generation?.tasks?.[0]?.generation_mode ?? 'formula')
const parameters=ref<Generation['parameters']>({...source?.generation?.parameters})
const tasks=ref<TaskRow[]>(stored?.tasks??editTasks(source?.generation?.tasks||[]))
const taskInput=ref(stored?.taskInput??!!source?.generation?.tasks)
const unresolved = ref(modern && !!source && templateMethod(source, caps?.profiles) === 'unknown')
const descriptor=computed(()=>catalog.value?.generators[method.value])
const model = ref(source?.generation?.model_id ?? '')
const modeProfiles = computed(() => catalog.value?.profiles.filter(p => p.generator === method.value && p.mode === mode.value) ?? [])
const modelChoices = computed(() => Object.entries(descriptor.value?.models ?? {}).filter(([,spec]) => spec.mode === mode.value))
const selectedModel = computed(() => descriptor.value?.models?.[model.value])
const conditions = computed(() => selectedModel.value?.conditions ?? [])
const rules = computed(() => controls(descriptor.value, mode.value, model.value))
function matchingModel() {
  const registered = modeProfiles.value.filter(p => p.available)
  const profileModel = namedProfile(registered, profile.value)?.model_id
  if (profileModel) return profileModel
  return defaultModel(modelChoices.value.map(([id]) => id), registered)
}
const lastFamily = new Map<string,string>()
function autoProfile() {
  if (model.value) profile.value = preferredProfile(profiles.value, lastFamily.get(method.value))?.name ?? ''
}
const airssFields = computed(() => seedFields(demo.value ? undefined : Object.keys(rules.value)))
const methodId = computed(() => source?.stage ? 'stage' : replaying.value ? 'replay' : unresolved.value ? 'unknown' : methodKey(method.value,mode.value))
const methodName = computed(() => t(...methodTitle(generatedSelection ? 'replay' : methodId.value)))
const activeMethod = computed(() => methodByKey(methodId.value))
const supported = computed(() => methods.filter(m => catalog.value?.generators[m.name]?.modes.includes(m.mode)).map(keyOf))
const editorRevision = ref(0)
const generatorEditor = ref<InstanceType<typeof GeneratorParameters>>()
const profiles = computed(() => modeProfiles.value.filter(p => !model.value || p.model_id === model.value))
const selectedProfile=computed(()=>profiles.value.find(p=>p.name===profile.value))
const profileInfo=computed(()=>caps?.profiles.find(p=>p.name===profile.value))
const taskProfile=computed(()=>!replaying.value&&(modern&&method.value!=='airss'?taskInput.value:profileInfo.value?.kind==='task'))
const layoutWarning = computed(() => taskProfile.value && !demo.value && !caps?.features?.includes('composition_layout')
  ? t('新建独立任务需要支持按组成分目录的计算端。请先保存草稿，升级计算端后重新连接。',
    'New independent tasks require composition folders. Save the draft, upgrade the agent and reconnect.') : '')
const separateRelaxation = computed(() => replaying.value || method.value!=='airss'|| (!!profileInfo.value && profileInfo.value.generator !== 'airss'))
const structured=computed(()=>modern&&!unresolved.value&&!replaying.value&&method.value!=='airss')
const generation=computed<Generation|undefined>(()=>{
  if(!structured.value)return
  return {name:method.value,mode:mode.value,parameters:effectiveParameters(parameters.value),
    ...(model.value ? { model_id: model.value } : {}),
    ...(taskProfile.value?{tasks:taskRows(tasks.value,mode.value)}:{})}
})
const pressures = computed(() => [...new Set((generation.value?.tasks ?? []).map(r => r.conditions.pressure)
  .filter((value): value is number => typeof value === 'number'))])
const pressureMismatch = computed(() => pressures.value.some(p => p !== Number(params.pressure_gpa)))
function loadProfile() {
  seedDraft.value = undefined
  const preset = selectedProfile.value
  if (preset?.shared_name) lastFamily.set(method.value, preset.shared_name)
  if (method.value === 'airss') {
    seed.value = preset?.seed ?? caps?.seed ?? ''
    parameters.value = {}
  } else parameters.value = { ...parameterDefaults(rules.value), ...preset?.parameters }
  const hasConditions = tasks.value.length > 1 || tasks.value.some(row => row.text.trim() || Object.keys(row.values ?? {}).length || row.id !== 'task-1')
  const fixedTasks = activeMethod.value?.input !== 'formula' || preset?.kind === 'task'
  if (fixedTasks && activeMethod.value?.input === 'formula' && !taskInput.value && systems.value.length) {
    tasks.value = formulaTasks()
  } else if (preset?.tasks?.length && !hasConditions) tasks.value = editTasks(trial ? preset.tasks.slice(0,1) : preset.tasks)
  else if (!tasks.value.length) tasks.value = [{ id: 'task-1', text: '' }]
  taskInput.value = fixedTasks || (taskInput.value && hasConditions)
  editorRevision.value++
}

function formulaTasks() {
  // Keep user-assigned identifiers by row while refreshing all edited formulas.
  const used = new Set(tasks.value.map(row => row.id))
  let index = 1
  return (systems.value.length ? systems.value : ['']).map((text, i) => {
    if (tasks.value[i]) return { id: tasks.value[i].id, text }
    while (used.has('task-' + index)) index++
    return { id: 'task-' + index++, text }
  })
}

function toggleTaskIds() {
  if (taskInput.value) tasks.value = formulaTasks()
  else formulas.value = tasks.value.map(row => row.text).join('\n')
}

type MethodInput = {
  profile: string; seed: string; seedDraft?: SavedForm['seedDraft']; tasks: TaskRow[]; taskInput: boolean; count: number
  parameters: Generation['parameters']; replay: string
}
const remembered = new Map<string, MethodInput>()
const lastModel = new Map<string, string>()
function remember() {
  lastModel.set(methodId.value, model.value)
  remembered.set(methodId.value + '/' + model.value, {
    seedDraft: seedEditor.value ? seedEditor.value.snapshot() : seedDraft.value,
    profile: profile.value, seed: seed.value, tasks: tasks.value, taskInput: taskInput.value,
    parameters: parameters.value, count: fields.value.count, replay: replay.value,
  })
}
function changeModel(id: string) {
  if (model.value === id) return
  remember()
  model.value = id
  restoreMethod(methodId.value)
}
let beforeReplay = false

function chooseMethod(key: string, initial = false) {
  if (key === methodId.value || source?.stage) return
  const next = methodByKey(key)
  if (key !== 'replay' && (!next || !supported.value.includes(key))) return
  if (!initial) dirty.value = true
  remember()
  if (replaying.value) relax.value = beforeReplay
  if (!next) {
    beforeReplay = relax.value
    relax.value = true
  }
  unresolved.value = false
  replaying.value = !next
  method.value = next?.name ?? 'airss'
  mode.value = next?.mode ?? 'formula'
  profile.value = ''
  model.value = lastModel.get(key) ?? matchingModel()
  restoreMethod(key)
}
function restoreMethod(key: string) {
  const previous = remembered.get(key + '/' + model.value)
  profile.value = previous?.profile ?? ''
  replay.value = previous?.replay ?? ''
  tasks.value = previous?.tasks ?? []
  if (previous) {
    parameters.value = previous.parameters
    seed.value = previous.seed
    seedDraft.value = previous.seedDraft
    fields.value.count = previous.count
    taskInput.value = previous.taskInput
    editorRevision.value++
  } else {
    fields.value.count = trial ? 1 : 10
    taskInput.value = false
    autoProfile()
    loadProfile()
  }
  failure.value = ''
  checked.value = []
}

function applyTemplate(value: { count: number; seed?: string; parameters?: Generation['parameters'] }) {
  dirty.value = true
  seedDraft.value = undefined
  if (value.seed !== undefined) seed.value = value.seed
  if (value.parameters) parameters.value = value.parameters
  fields.value.count = value.count
  editorRevision.value++
}

const needsProfile = computed(() => activeMethod.value && activeMethod.value.resource !== 'optional')
const warnings = computed(() => {
  const result: Record<string, string> = {}
  for (const item of methods) {
    const rows = checks.value?.checks.filter(r => r.group === 'generators' && r.component === item.name) ?? []
    const registered = catalog.value?.profiles.some(p => p.generator === item.name && p.mode === item.mode && p.available)
    const needs = item.resource !== 'optional' && !registered
    if (needs) result[keyOf(item)] = t('暂无匹配的生成器配置','No matching generator configuration')
    else if (rows.some(row => blocked(row) && (!row.profile || row.profile === profile.value)))
      result[keyOf(item)] = t('有必需组件缺失','Required components missing')
  }
  return result
})
const unsupported = computed(() => structured.value && !!catalog.value && (
  !supported.value.includes(methodId.value) || (model.value && selectedModel.value?.mode !== mode.value)
  || (mode.value === 'property' && !selectedModel.value) || Object.keys(parameters.value).some(k => !Object.hasOwn(rules.value, k))
))
const mismatch = computed(() => modern && !!catalog.value && !!profile.value && !selectedProfile.value?.available)
const sheet = !source?.stage && (modern || demo.value)
function legacyProfile() {
  unresolved.value = false
  method.value = profileInfo.value?.generator ?? 'airss'
  mode.value = method.value === 'airss' ? 'formula' : ''
  replay.value = ''
  replaying.value = false
}
function openSave() {
  if (quantity.value && !quantity.value.reportValidity()) return
  if (!checkControls()) return
  templateName.value = name.value
  saving.value = true
}
function checkControls() {
  if (structured.value && taskProfile.value && (!tasks.value.length ||
    new Set(tasks.value.map(row => row.id)).size !== tasks.value.length || tasks.value.some(row => !validTaskId(row.id)))) {
    const ids = tasks.value.map(row => row.id)
    const index = ids.findIndex((id, i) => !validTaskId(id) || ids.indexOf(id) !== i)
    drawer.value = null
    void nextTick(() => reveal(form.value?.querySelectorAll<HTMLElement>('[data-test=task-id]')[index]))
    report(Error(t('请检查任务编号，不能重复、留空或使用保留名称','Check for duplicate, empty or reserved task IDs')))
    return false
  }
  if (structured.value && mode.value === 'property') {
    for (const row of tasks.value) {
      const key = invalidTarget(row, conditions.value)
      if (key) {
        drawer.value = null
        void nextTick(() => reveal(form.value?.querySelectorAll<HTMLElement>('[data-test="target-' + key + '"]')[tasks.value.indexOf(row)]))
        report(Error(t('请检查任务的目标条件','Check the target for task') + ' ' + row.id + ' · ' + targetLabel(key)))
        return false
      }
    }
  }
  if (seedEditor.value && !seedEditor.value.validate()) {
    drawer.value = 'generation'
    void nextTick(() => seedEditor.value?.validate())
    report(Error(t('请核对 AIRSS 结构生成模板（.cell）中的参数。','Check the AIRSS structure generation template (.cell).')))
    return false
  }
  if (generatorEditor.value && !generatorEditor.value.validate()) {
    void focusProblem('generation')
    report(Error(t('请修正标记的生成参数。','Check the highlighted generation parameters.')))
    return false
  }
  return true
}
const systems = computed(() => formulas.value.split(/[\s,，;；]+/).filter(Boolean))
const showingInputs = ref(false)
const checked = shallowRef<(string | null)[]>([])
watch(formulas, () => { checked.value = []; showingInputs.value = false })
const reportRows = computed(() => {
  const seen = new Set<string>()
  return checked.value.map((formula, i) => {
    const repeated = !!formula && seen.has(formula)
    if (formula) seen.add(formula)
    return { input: systems.value[i], formula, repeated }
  })
})
const fields = ref<ResourceFields>({
  count: source?.options.num_structures ?? 10, chunk: source?.options.chunk_size ?? 1,
  workers: source?.workers ?? 1, timeout: source?.options.candidate_timeout ?? caps?.timeout ?? 600,
  total: source?.options.max_running_time ?? '', cap: stored?.cpuBudget ?? '',
  omp: stored?.params?.omp_num_threads ?? source?.relaxation.omp_num_threads ?? caps?.relaxation.omp_num_threads ?? 1,
  mkl: stored?.params?.mkl_num_threads ?? source?.relaxation.mkl_num_threads ?? caps?.relaxation.mkl_num_threads ?? 1,
})
const original = shallowRef<Partial<ResourceFields>>()
const advanced = ref(false)
const models = computed(() => Object.entries(caps?.models || {}).filter(([, ok]) => ok).map(([key]) => key))
const relax = ref(source ? !!source.relaxation.backend : !!models.value.length)
const params = reactive({
  optimizer: 'FIRE', max_iterations: 200, fmax: 0.1, pressure_gpa: 0.001,
  device: 'cpu', batch_size: 1, keep: false, backend: 'symmetrix', ...caps?.relaxation,
  model: models.value[0] || '', ...source?.relaxation,...stored?.params,
})
const defaults = source ? undefined : host.value?.defaults
const slurm = ref(!!caps?.slurm_only || !!source?.slurm || defaults?.execution === 'slurm')
const canOptimize = computed(() => !trial && !demo.value && caps?.features?.includes('auto_optimize')
  && (method.value === 'airss' || !!replay.value) && !taskProfile.value && relax.value && params.backend === 'symmetrix')
const selectedAuto = ref(!!source?.optimization)
const automatic = computed(() => !!canOptimize.value && selectedAuto.value)
const cpu = ref(source?.optimization?.cpu_budget ?? stored?.cpuBudget ?? 1)
const cards = ref(source?.optimization?.gpu_budget || 1)
const multiGpu = computed(() => slurm.value && caps?.features?.includes('slurm_multi_gpu'))
const calibrationId = ref(stored?.settings.optimization?.calibration_id || '')
const calibratedSettings = ref('')
const accepted = ref('')
const pending = ref(false)
const needsGpu = computed(() => (!replaying.value &&
  (descriptor.value?.external || ['mattergen','crystalflow'].includes(method.value) || selectedProfile.value?.runtime?.device === 'cuda'))
  || (relax.value && params.device.startsWith('cuda')))
const resources = useSlurm(host.value!, () => capabilities.value, () => slurm.value, () => needsGpu.value,
  () => automatic.value, stored?.scheduler ?? source?.slurm)
const schedulerData = computed(() => {
  const options = nonempty(resources.fields)
  if (automatic.value) {
    delete options.cpus_per_task
    if (!needsGpu.value) delete options.gres
  }
  return options
})
type NodeReport = Pick<NonNullable<typeof caps>, 'python' | 'core' | 'cpus' | 'tools' | 'models' | 'packages'> & {
  node: string; job: string; visible_gpus: number | null; checks?: CheckReport['checks']
  storage?: { path: string; shared: boolean }
}
const nodeReport = shallowRef<NodeReport>()
const missingCuda = computed(() => params.backend === 'symmetrix' && params.device === 'cuda'
  && (slurm.value ? nodeReport.value : caps)?.tools['libcudart.so'] === false)
const probeOptions = computed(() => probeFlags(schedulerData.value))
const nodeWarning = computed(() => nodeReport.value && probeWarning(probeOptions.value, nodeReport.value.visible_gpus))
let probeVersion = 0
async function checkNode() {
  if (busy.value || resources.issue || !confirmProbe(probeOptions.value)) return
  nodeReport.value = undefined
  busy.value = true
  const version = ++probeVersion
  try {
    const result = await api<NodeReport>(`/environments/${environment.value}/probe`, {
      confirmed: true, slurm: probeOptions.value, ...(modern ? {target:target.value} : {}), ...(customStorage ? { storage: storage.value } : {}),
    })
    if (version === probeVersion) {
      nodeReport.value = result
      void syncSlurmPreferences(host.value).catch(report)
    }
  } catch (error) { if (version === probeVersion) report(error) }
  finally { busy.value = false }
}
const templateName = ref('')
const quantity = ref<HTMLInputElement>()
const saving = ref(false)
const seedEditor = ref<InstanceType<typeof SeedEditor>>()
const uid = ref(stored?.uid??newId())
const threads = computed(() => ({ omp_num_threads: automatic.value ? 1 : fields.value.omp, mkl_num_threads: automatic.value ? 1 : fields.value.mkl }))
const settings = computed<Settings>(() => ({
  name: name.value.trim(),
  ...(!taskProfile.value ? { formulas: systems.value } : {}),
  ...(replay.value ? { replay: replay.value } : generation.value ? {generation:generation.value,...(profile.value?{profile:profile.value}:{})} : profile.value ? { profile: profile.value, ...(modern&&method.value==='airss'&&!taskProfile.value&&selectedProfile.value?.seed?{seed:seed.value}:{}) } : { seed: seed.value }),
  ...(source?.stage ? { stage: source.stage } : {}),
  workers: automatic.value ? 1 : fields.value.workers,
  ...(automatic.value ? { optimization: {
    cpu_budget:cpu.value, gpu_budget:params.device === 'cuda' ? cards.value : 0,
    ...(accepted.value ? {calibration_id: accepted.value} : {}),
  } } : {}),
  options: {
    num_structures: fields.value.count, candidate_timeout: fields.value.timeout, chunk_size: automatic.value ? 1 : fields.value.chunk,
    ...(fields.value.total !== '' ? { max_running_time: fields.value.total } : {})
  },
  relaxation: relax.value ? { ...params, ...threads.value, batch_size: params.backend === 'torch_sim' ? params.batch_size : 1 }
    : threads.value,
  ...(slurm.value ? { slurm: schedulerData.value } : {}),
}))
const systemCount = computed(() => taskProfile.value&&modern?tasks.value.length:new Set(checked.value.length ? checked.value.filter(Boolean) : systems.value).size)
const node = shallowRef<NodeSnapshot>()
const nodeProblem = ref('')
const loadingNode = ref(false)
const supportsCap = !!caps?.features?.includes('cpu_budget')
const supportsNode = !!caps?.features?.includes('node_resources')
const simple = computed(() => !profile.value && !replaying.value && !structured.value)
const hostLimit = computed(() => cpuLimit(caps?.cpus ?? 0, node.value))
const taskCount = computed(() => {
  if (taskProfile.value) return structured.value ? tasks.value.length : null
  // Counts are authoritative only after normalization on the computing host.
  return checked.value.length ? systemCount.value : null
})
const runtime = computed(() => {
  if (!structured.value && !(modern && selectedProfile.value && !replay.value)) return
  const registered = selectedProfile.value?.runtime
  if (!registered && profile.value) return
  const devices = descriptor.value?.devices
  return { device: devices?.length === 1 ? devices[0] : 'cpu', ...registered }
})
const effective = computed(() => automatic.value ? { ...fields.value, omp:1, mkl:1, chunk:1, workers:1, cap:cpu.value } : fields.value)
const estimate = computed(() => estimateResources(effective.value, settings.value, taskCount.value, hostLimit.value, undefined, runtime.value))
const view = computed(() => plan.value
  ? estimateResources(effective.value, settings.value, taskCount.value, hostLimit.value, plan.value, runtime.value)
  : estimate.value)
const issue = computed(() => resources.issue || (automatic.value && params.device === 'cuda' && cards.value > 1 && !multiGpu.value
  ? t('当前环境尚未开放自动多卡。请将 GPU 总卡数设为 1。', 'Automatic multi-GPU runs are unavailable here. Set the GPU budget to 1.')
  : resourceProblem(effective.value, settings.value, view.value, t)))
const request = computed(() => ({
  environment: id, id: uid.value,
  settings: modern ? { ...settings.value, check_environment: true } : settings.value,
  ...(customStorage ? { storage: storage.value } : {}),
  ...(!automatic.value && !slurm.value && supportsCap && fields.value.cap !== '' ? { cpu_budget: fields.value.cap } : {}),
}))

const generationSummary = computed(() => {
  if (replaying.value) return experiments.value.find(row => row.id === replay.value)?.name ?? t('选择来源实验','Choose an experiment')
  if (seedEditor.value?.issues.length) return t('请检查 .cell 模板','Check .cell template')
  const values: Record<string, unknown> = settings.value.seed !== undefined
    ? seedValues(settings.value.seed) : generation.value?.parameters ?? {}
  const keys = orderedFields(methodId.value, Object.keys(values)).filter(key => values[key] != null && values[key] !== '')
  const changed = new Set(seedEditor.value?.changed ?? generatorEditor.value?.changed)
  const summary = [...keys.filter(key => changed.has(key)), ...keys.filter(key => !changed.has(key))]
  const labels = summary.slice(0, 3).map(key => parameterLabel(key, methodId.value) + ' ' + displayValue(values[key]))
  return labels.join(' · ') || profile.value || t('默认参数','Defaults')
})
const summaries = computed(() => ({
  generation: generationSummary.value,
  relaxation: relax.value
    ? [params.backend === 'symmetrix' ? 'Symmetrix' : params.backend, params.model, params.device.toUpperCase(), params.pressure_gpa + ' GPa'].filter(Boolean).join(' · ')
    : t('只生成初始候选','Generation only'),
  resources: [
    demo.value ? t('演示环境','Demo mode') : slurm.value ? 'Slurm' : t('直接计算','Direct execution'),
    automatic.value ? t('自动优化','Automatic') + ' · ' + cpu.value + ' CPU' : t('并发上限','Peak tasks') + ' ' + fields.value.workers,
    automatic.value ? '' : view.value.threads != null ? view.value.threads + t(' 线程/任务',view.value.threads === 1 ? ' thread/task' : ' threads/task') : '',
    slurm.value ? schedulerData.value.partition : '',
    slurm.value ? schedulerData.value.gres : '',
    !automatic.value && fields.value.chunk > 1 ? t('每批 ', 'Chunk ') + fields.value.chunk : '',
  ].filter(Boolean).join(' · '),
  storage: storage.value || t('默认工作区','Default workspace'),
}))
const sections = computed(() => (Object.keys(drawers.value) as Drawer[]).filter(key =>
  key === 'storage' ? !demo.value : key !== 'generation' || (!unresolved.value && !source?.stage)))
const expanded = computed(() => drawer.value === 'resources' && slurm.value ||
  drawer.value === 'generation' && method.value === 'pyxtal')

// Keep editors mounted across drawer switches, including incomplete .cell and numeric edits.
async function openDrawer(key: Drawer) {
  drawer.value = key
  if (key === 'resources' && !taskProfile.value && systems.value.length && !checked.value.length) {
    void inspectFormulas().catch(error => { if (!closed && drawer.value === 'resources') report(error) })
  }
  await nextTick()
  const content = form.value?.querySelector<HTMLElement>('.drawer-content')
  if (content) content.scrollTop = 0
  form.value?.querySelector<HTMLElement>('#drawer-title')?.focus({ preventScroll: true })
}
async function closeDrawer() {
  const key = drawer.value
  drawer.value = null
  await nextTick()
  form.value?.querySelector<HTMLElement>('[data-test="open-' + key + '"]')?.focus()
}
function cycleDrawerFocus(event: KeyboardEvent) {
  if (!overlay.value) return
  const panel = event.currentTarget as HTMLElement
  const first = panel.querySelector<HTMLButtonElement>(':scope > header button')
  const last = panel.querySelector<HTMLButtonElement>(':scope > footer button')
  const title = panel.querySelector('#drawer-title')
  if (event.shiftKey && (event.target === first || event.target === title)) {
    event.preventDefault()
    last?.focus()
  } else if (!event.shiftKey && event.target === last) {
    event.preventDefault()
    first?.focus()
  }
}
function reveal(field?: HTMLElement | null) {
  if (!field) return
  for (let parent = field.parentElement; parent; parent = parent.parentElement) {
    if (parent instanceof HTMLDetailsElement) parent.open = true
  }
  field.focus({ preventScroll: true })
  field.scrollIntoView({ block: 'center', inline: 'nearest' })
}
async function focusProblem(key: Drawer | null, selector?: string) {
  drawer.value = key
  await nextTick()
  const section = form.value?.querySelector<HTMLElement>(key ? '[data-drawer="' + key + '"]' : '.generation-body')
  if (!section) return
  const target = selector && section.querySelector<HTMLElement>(selector)
  reveal(target || section.querySelector<HTMLElement>('input:invalid, select:invalid, textarea:invalid, [aria-invalid=true], .invalid, .has-error input') ||
    section.querySelector<HTMLElement>('input:not(:disabled), select:not(:disabled), textarea:not(:disabled), button:not(:disabled)'))
}
function fieldDrawer(field: HTMLElement): Drawer | null {
  const section = field.closest<HTMLElement>('[data-drawer]')
  return section ? section.dataset.drawer as Drawer : null
}
async function locateError(message: string, fallback?: Drawer) {
  const controls = form.value?.querySelectorAll<HTMLElement>('input[name], select[name], textarea[name], [id^="control-"]')
  if (!controls) return
  const fields = new Map<string, HTMLElement>()
  for (const element of controls) {
    const key = element.getAttribute('name') || element.id.slice(8)
    if (!element.matches(':disabled') && !fields.has(key)) fields.set(key, element)
  }
  const key = experimentField(message, [...fields.keys()])
  const field = key && fields.get(key)
  if (!field) {
    if (fallback) await focusProblem(fallback)
    return
  }
  drawer.value = fieldDrawer(field)
  if (key === 'raw-seed') seedEditor.value?.revealRaw()
  await nextTick()
  reveal(field)
}
function invalidControl() {
  const field = form.value?.querySelector<HTMLInputElement>('input:invalid:not([form]),select:invalid,textarea:invalid')
  if (!field) return false
  drawer.value = fieldDrawer(field)
  void nextTick(() => {
    reveal(field)
    field.reportValidity()
  })
  return true
}

// Input events include temporarily invalid values. Also track changes made by editor buttons.
watch([fields, tasks, parameters, seed, storage, selectedAuto, calibrationId, relax, params], () => {
  if (!loadingCatalog.value) dirty.value = true
}, { deep: true })
let revision = 0
let nodeVersion = 0
function markEdited() {
  dirty.value = true
  // Incomplete edits may be held by a child without changing the serialized request yet.
  if (busy.value || plan.value) invalidate()
}
function invalidate() {
  revision++
  plan.value = undefined
}
watch([request, () => fields.value.cap, environment, connected, capabilities, hostLimit, runtime], invalidate, { flush: 'sync' })
onBeforeUnmount(() => { revision++; nodeVersion++; probeVersion++ })

async function refreshNode() {
  if (!supportsNode) return
  const version = ++nodeVersion
  loadingNode.value = true
  nodeProblem.value = ''
  try {
    const result = await api<NodeSnapshot>(`/environments/${environment.value}/resources`)
    if (version === nodeVersion) node.value = result
  } catch {
    if (version === nodeVersion) nodeProblem.value = t('刷新失败，请检查连接。以下次核验为准。', 'Refresh failed. Check the connection and revalidate.')
  } finally {
    if (version === nodeVersion) loadingNode.value = false
  }
}
onMounted(refreshNode)
watch(connected, online => {
  if (online) void refreshNode()
  else {
    drawer.value = null
    nodeVersion++
    loadingNode.value = false
  }
})

const duplicates = computed(() => systems.value.length - new Set(systems.value).size)
const simplePreview = computed(() => taskProfile.value?tasks.value.slice(0,8).map(r=>r.id).join(" · "):systems.value.length > 8 ? systems.value.slice(0, 8).join(' · ') + ' …' : systems.value.join(' · '))
const target=computed<Target>(()=>({
  generator:method.value,mode:mode.value,operation:replaying.value?'replay':relax.value?'search':'generate',
  backend:params.backend,device:params.device.split(':')[0],model:params.model,profile:profile.value,slurm:slurm.value,gres:String(schedulerData.value.gres||''),
}))
watch([probeOptions, target, storage, environment, capabilities, connected], () => {
  probeVersion++
  nodeReport.value = undefined
}, { flush: 'sync' })
function issueLabel(row: CheckReport['checks'][number]) {
  if (row.group !== 'generators') return checkLabel(row)
  if (row.key === 'buildcell' || row.key === 'ap' || row.key === row.component) return t('结构生成程序','Generation software')
  return checkLabel(row)
}
const blockers=computed(()=>checks.value?.checks.filter(blocked)||[])
let current=0
let timer:ReturnType<typeof setTimeout>
let closed=false
async function diagnose(){
  const sequence=++current
  const data=await api<CheckReport>(url+'/diagnostics',{target:target.value})
  if(sequence===current&&!closed)checks.value=data
  return data
}
watch(target,()=>{
  current++;probeVersion++;checks.value=undefined;nodeReport.value=undefined
  clearTimeout(timer)
  if(catalog.value)timer=setTimeout(()=>diagnose().catch(report),250)
},{flush:'sync'})
async function loadCatalog() {
  if (!modern || loadingCatalog.value) return
  loadingCatalog.value = true
  try {
    const info=await api<Catalog>(url+'/generators')
    if(closed)return
    catalog.value=info
    const restored = namedProfile(info.profiles, profile.value)
    if (restored?.shared_name) {
      profile.value = restored.name
      lastFamily.set(restored.generator, restored.shared_name)
    }
    if (requested && !source && !stored) chooseMethod(requested, true)
    if (source?.generation && !model.value && modelChoices.value.length) {
      const saved = source.generation.tasks?.[0]?.conditions
      const spec = saved && modelChoices.value.find(([,v]) => v.conditions.length > 0
        && v.conditions.length === Object.keys(saved).length && v.conditions.every(c => Object.hasOwn(saved, c.key)))
      model.value = spec?.[0] ?? matchingModel()
    }
    if (source?.generation && model.value && !profile.value) autoProfile()
    if (source?.generation && !unresolved.value && selectedProfile.value?.available !== false && descriptor.value) {
      parameters.value = restoredParameters(methodId.value, rules.value, parameters.value, selectedProfile.value?.parameters)
    }
    if(source && !source.generation && profile.value){
      const preset=info.profiles.find(p=>p.name===profile.value)
      if(preset?.available && templateMethod(source, info.profiles) !== 'unknown'){
        unresolved.value = false
        method.value=preset.generator;mode.value=preset.mode;model.value=preset.model_id??''
        if(method.value!=='airss')loadProfile()
        else if(!source?.seed&&preset.seed)seed.value=preset.seed
      }
    }
    if (unresolved.value) drawer.value = null
    await diagnose()
  } catch(e){if(!closed)report(e)}
  finally { loadingCatalog.value = false }
}
onMounted(loadCatalog)
onBeforeUnmount(()=>{closed=true;current++;clearTimeout(timer)})
async function configure() {
  function openSetup() {
    returnToSetup.value = { environment: id, target: target.value, modelId: model.value, scheduler: settings.value.slurm }
    go('environments')
  }
  if (!canSaveDraft.value) requestLeave(openSetup)
  else if (await saveDraft()) openSetup()
}
async function saveDraft() {
  if (busy.value || !canSaveDraft.value || id !== environment.value) return false
  busy.value = true
  const version = revision
  try {
    const pendingSeed = seedEditor.value ? seedEditor.value.snapshot() : seedDraft.value
    const data: SavedForm = {
      settings: settings.value, formulas: formulas.value, params: { ...params, ...threads.value },
      scheduler: resources.fields, storage: storage.value, target: target.value,
      tasks: tasks.value, taskInput: taskInput.value, uid: uid.value,
      // Older clients restore relaxation and resources at step 2.
      flowVersion: 2, step: drawer.value === 'resources' || drawer.value === 'relaxation' || plan.value ? 2 : 1,
      ...(methodId.value === 'airss.formula' ? { seed: seed.value, seedDraft: pendingSeed } : {}),
      ...(fields.value.cap !== '' ? { cpuBudget: fields.value.cap } : {}),
    }
    if (data.settings.optimization && calibrationId.value && (pending.value || accepted.value)) {
      data.settings = { ...settings.value, optimization: { ...data.settings.optimization, calibration_id: calibrationId.value } }
    }
    await api(url + '/draft', data)
    if (closed) return false
    if (version !== revision) {
      report(t('保存期间输入已变化，请再次保存草稿。','Inputs changed while saving. Save the draft again.'))
      return false
    }
    dirty.value = false
    ElMessage.success(t('草稿已保存在本机','Draft saved locally'))
    return true
  } catch (error) {
    report(error)
    return false
  } finally { busy.value = false }
}
async function importCSV(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  try {
    if (file.size > 3000000) throw Error(t('CSV 文件超过 3 MB', 'CSV exceeds 3 MB'))
    const text = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
    formulas.value = (await api<string[]>('/formulas', { text })).join('\n')
  } catch (error) { report(error) }
  finally { input.value = '' }
}
async function save() {
  if (!config.value || !templateName.value.trim()) return
  if (templateName.value in config.value.templates && !confirm(t('覆盖同名模板？', 'Replace this template?'))) return
  try {
    const value = JSON.parse(JSON.stringify(settings.value)) as Settings
    if (value.optimization) delete value.optimization.calibration_id
    config.value.templates = await api('/templates', { name: templateName.value, value })
    saving.value = false
    ElMessage.success(t('模板已保存', 'Template saved'))
  } catch (error) { report(error) }
}
async function inspectFormulas(show = false) {
  const previous = systems.value
  const rows = await api<(string | null)[]>('/formulas/validate', { environment: environment.value, formulas: systems.value })
  if (previous !== systems.value) throw Error(t('化学式已变化，请重新检查。', 'Formula input changed. Check again.'))
  checked.value = rows
  showingInputs.value = show || rows.includes(null)
  if (rows.includes(null)) throw Error(t('请修正标记的无效化学式。', 'Correct the flagged formulas.'))
}
// The form may change while storage, normalization or preflight calls are in flight.
// Check the revision after each await, even if the user restored the previous value.
async function checkInputs(version: number) {
  if (!name.value.trim()) {
    await focusProblem(null, '[data-test=name]')
    throw Error(t('请填写实验名称', 'Enter an experiment name'))
  }
  if (unresolved.value) {
    await focusProblem(null, '[data-test=method-picker]')
    throw Error(t('请先选择此模板使用的生成方法。','Choose a generation method for this template.'))
  }
  if (layoutWarning.value) throw Error(layoutWarning.value)
  if (unsupported.value || mismatch.value) {
    await focusProblem(null, '[data-test=profile], [data-test=target-model]')
    throw Error(t('当前环境不支持已保存的方法、参数或生成器配置。请更换配置或升级计算端。','Saved settings unavailable. Choose another generator configuration or upgrade the agent.'))
  }
  if (modern && needsProfile.value && !selectedProfile.value?.available) {
    await focusProblem(null, '[data-test=profile]')
    throw Error(t('请选择匹配的生成器配置。','Select a matching generator configuration.'))
  }
  if (replaying.value && !replay.value) {
    await focusProblem(null, '[data-test=replay]')
    throw Error(t('请选择重放来源','Choose a replay source'))
  }
  if (source?.generation && !modern) throw Error(t('此模板需要新版 Linux 计算端','Upgrade the Linux core for this template'))
  if (!checkControls() || invalidControl()) return false
  if (taskProfile.value && structured.value) {
    if (mode.value !== 'unconditional' && mode.value !== 'property' && tasks.value.some(r => !r.text.trim())) {
      await focusProblem(null, '[data-test=task-input]')
      throw Error(t('请填写每个任务的条件','Enter conditions for every task'))
    }
    if (mode.value === 'chemical_system') {
      const invalid = taskRows(tasks.value, mode.value).findIndex(row => {
        const elements = row.conditions.elements || []
        return !elements.length || elements.length !== new Set(elements).size || elements.some(e => !/^[A-Z][a-z]?$/.test(e))
      })
      if (invalid >= 0) {
        drawer.value = null
        await nextTick()
        reveal(form.value?.querySelectorAll<HTMLElement>('[data-test=task-input]')[invalid])
        throw Error(t('请用空格或逗号分隔元素符号，元素不能重复','Use distinct element symbols separated by spaces or commas'))
      }
    }
  }
  if (trial && (systemCount.value !== 1 || fields.value.count !== 1)) throw Error(t('试算只允许 1 个任务和 1 个候选','Trials require one task and one candidate'))
  if (picker.value) {
    try { destination.value = await picker.value.check() }
    catch (error) {
      if (version === revision) await focusProblem('storage', '#storage-parent')
      throw error
    }
    if (version !== revision) return false
  }
  if (!taskProfile.value) {
    try {
      if (!systems.value.length) throw Error(t('请输入化学式', 'Enter chemical formulas'))
      await inspectFormulas()
    } catch (error) {
      if (version === revision) await focusProblem(null, '[data-test=formulas]')
      throw error
    }
    if (version !== revision) return false
  }
  if (issue.value) {
    await locateError(issue.value, 'resources')
    throw Error(issue.value)
  }
  return version === revision
}

async function checkCalibration() {
  if (busy.value || !connected.value || waitingForCatalog.value) return false
  busy.value = true
  const version = revision
  try { return await checkInputs(version) && version === revision && automatic.value }
  catch (error) {
    if (version === revision) report(error)
    return false
  } finally { busy.value = false }
}
async function preview() {
  if (plan.value || busy.value || !connected.value || waitingForCatalog.value || loadingNode.value || (pending.value && automatic.value)) return
  failure.value = ''
  busy.value = true
  const version = revision
  let problem: Drawer | null = null
  let checkingPlan = false
  try {
    if (!(await checkInputs(version)) || version !== revision) return
    const data = request.value
    if (modern) {
      clearTimeout(timer)
      const result = await diagnose()
      if (version !== revision || checks.value !== result) return
      const missing = result.checks.filter(blocked)
      if (missing.length) {
        if (missing.some(row => row.group === 'relaxation')) problem = 'relaxation'
        throw Error(t('请先补齐计算环境','Resolve missing components') + ' · ' + missing.map(issueLabel).join(', '))
      }
    }
    problem = 'resources'
    if (slurm.value && nodeReport.value?.checks?.some(blocked)) {
      throw Error(t('计算节点检查发现必需组件缺失，请修复并重新检查。','Resolve the missing compute-node requirements and recheck.'))
    }
    if (slurm.value && nodeReport.value?.storage?.shared === false) {
      problem = 'storage'
      throw Error(t('计算节点无法访问指定目录，请改选共享目录或重新检查。','Choose a shared folder or recheck the compute node.'))
    }
    if (customStorage) {
      problem = 'storage'
      const result = await api<StorageInfo>(url + '/storage/check', { path: storage.value })
      if (version !== revision) return
      destination.value = result
    }
    problem = null
    checkingPlan = true
    const result = await api<Plan>('/experiments/validate', data)
    if (version !== revision) return
    if (result.id !== data.id || !result.preview) throw Error(t('预检结果不匹配，请重试。','Preflight mismatch. Validate again.'))
    plan.value = result
    if (issue.value) {
      const message = issue.value
      plan.value = undefined
      problem = 'resources'
      throw Error(message)
    }
    drawer.value = null
    await nextTick()
    form.value?.querySelector<HTMLElement>('.review h1')?.focus()
    window.scrollTo(0, 0)
  } catch (error) {
    if (version !== revision) return
    report(error)
    if (problem || checkingPlan) await locateError(failure.value, problem ?? undefined)
  } finally { busy.value = false }
}
async function submit() {
  if (!connected.value || busy.value || !plan.value || issue.value) return
  if (trial && !confirm(t('确认启动独立的单样本试算并使用所示资源？','Start this independent one-sample trial using the shown resources?'))) return
  failure.value = ''
  busy.value = true
  const version = revision
  try {
    const entry = await api<Experiment>('/experiments', { ...request.value, preview: plan.value.preview })
    if (slurm.value && id === environment.value) void syncSlurmPreferences(host.value).catch(report)
    if (version !== revision) return
    dirty.value = false
    if (modern && !trial) {
      const saved = await api<SavedForm | undefined>(url + '/draft').catch(() => undefined)
      if (saved?.uid === uid.value) await api(url + '/draft', {}).catch(report)
    }
    // Registration succeeded. A failed list refresh must not expose the submit action again.
    try { await loadList() }
    finally {
      if (!closed && id === environment.value) {
        go('experiments', experiments.value.some(row => row.id === entry.id) ? entry.id : undefined)
      }
    }
    ElMessage.success(t('实验已登记', 'Experiment registered'))
  } catch (error) {
    if (desktopSsh.value && error instanceof ApiError && error.status === 502 && !closed) {
      invalidate()
      report(t('未收到提交结果。重连后请先核对计算端实验登记，客户端不会自动重新提交。',
        'No submission result received. Check the remote experiment registration after reconnecting. The client will not resubmit.'))
      return
    }
    // The agent rechecks settings at submission. An allocation or path may have changed since preview.
    const rejected = error instanceof ApiError && (error.status === 400 || error.status === 422)
    if (rejected || /preview|configuration changed|budget|allocation/i.test(String(error))) invalidate()
    report(error)
    if (rejected) await locateError(failure.value)
  } finally { busy.value = false }
}
async function edit() {
  if (busy.value) return
  plan.value = undefined
  failure.value = ''
  await nextTick()
  form.value?.querySelector<HTMLElement>('.editor-title h1')?.focus()
  window.scrollTo(0, 0)
}
</script>
<template>
  <div v-if="!caps" class="card empty">
    <button class="button primary" @click="go('environments')">{{ t('请先连接计算环境','Connect a computing environment') }}</button>
  </div>
  <template v-else>
    <div class="notice warn" v-if="trial">{{t('单样本试算 · 将创建独立实验，确认后才申请资源。','One-sample trial · A separate experiment. No allocation until confirmed.')}}</div>
    <form ref="form" class="experiment-editor" :class="{'drawer-open':drawer, 'drawer-wide':expanded}"
      :inert="!connected" novalidate @submit.prevent @input.capture="markEdited" @change.capture="markEdited">
      <div v-show="!plan" class="editor-layout" :inert="overlay">
        <section class="stack generation-body">
          <div class="row editor-title">
            <h1 v-if="!plan" tabindex="-1">{{label('new')}}</h1>
            <span class="grow"/>
            <button v-if="canSaveDraft" type="button" class="button ghost small" :disabled="busy" data-test="save-draft" @click="saveDraft()">
              {{t('保存草稿','Save draft')}}
            </button>
            <button type="button" class="button ghost small" :disabled="busy || unresolved || unsupported || mismatch || (replaying && !replay)" @click="openSave">
              <Icon name="save" :size="16"/>{{t('保存为模板','Save template')}}
            </button>
          </div>
          <label class="experiment-name">
            <input v-model="name" required maxlength="150" :aria-label="t('实验名称','Experiment name')"
              :placeholder="t('填写实验名称','Experiment name')" name="name" data-test="name">
            <Icon name="edit" :size="17"/>
          </label>
          <div class="row wrap method-row">
            <span v-if="sheet">{{t('生成方法','Generation method')}}</span>
            <MethodMenu v-if="sheet" :selected="methodId" :supported="demo?['airss.formula']:supported" :replay="!demo"
              :warnings="demo?{}:warnings" :disabled="busy || waitingForCatalog" @select="chooseMethod"/>
            <h2 v-else data-test="method-name">{{methodName}}</h2>
            <span class="grow"/>
            <ApplyTemplate v-if="!trial && !replaying && !unresolved && (modern || demo) && Object.keys(config?.templates ?? {}).length" :method="methodId" :profiles="profiles"
              :current="settings" :rules="rules" :seed-fields="airssFields" :disabled="busy || !!seedEditor?.issues.length || unsupported || mismatch" @apply="applyTemplate"/>
          </div>
          <p class="method-description" v-if="activeMethod && activeMethod.name!=='airss'">{{t(...activeMethod.description)}}</p>
          <p v-if="unresolved" class="notice warn">{{t('无法确定原方法。请选择方法或恢复原来的生成器配置。','Select a method or restore the original generator configuration.')}}</p>
          <p v-if="modern && !caps?.features?.includes('generator_targets') && !replaying"
            class="notice warn" data-test="generator-upgrade">
            {{t('设置性质目标、新采样参数或晶体约束需要升级 Linux 计算端并重新连接。',
              'Upgrade the Linux core and reconnect for property targets, new sampling controls and crystal constraints.')}}
          </p>
          <p v-if="layoutWarning" class="notice warn" data-test="layout-upgrade">{{layoutWarning}}</p>
          <p class="notice" v-if="source?.stage">{{ generatedSelection
            ?t('固定输入为选中的初始结构','Frozen input from selected initial structures')
            :t('固定输入为选中的已弛豫结构','Frozen input from selected relaxed structures') }} · {{source.stage}}</p>
          <div v-else-if="modern && !catalog" class="notice">
            <span v-if="loadingCatalog">{{t('正在加载算法目录…','Loading methods…')}}</span>
            <button v-else type="button" class="link" @click="loadCatalog">{{t('重新加载算法目录','Reload methods')}}</button>
          </div>
          <template v-else-if="modern && !replaying && !unresolved">
            <p v-if="unsupported" class="notice warn">{{t('当前计算端不支持已保存的方法或参数。请升级计算端后重试。','This agent does not support the saved method or parameters. Upgrade the agent and retry.')}}</p>
            <label v-if="modelChoices.length>1 || mode==='property' && modelChoices.length">
              {{mode==='property'?t('目标性质','Target property'):t('官方模型','Official model')}}
              <select :value="model" name="model_id" data-test="target-model" @change="changeModel(($event.target as HTMLSelectElement).value)">
                <option v-for="[key,spec] in modelChoices" :key="key" :value="key">
                  {{spec.conditions.map(c=>targetLabel(c.key)+(c.unit?' ('+c.unit+')':'')).join(' + ') || t(...modelTitle(key))}}
                  {{modeProfiles.some(p=>p.available && p.model_id===key)?'':t(' · 未配置',' · Unconfigured')}}
                </option>
              </select>
              <small v-if="mode==='property'">{{model}}</small>
            </label>
            <label v-if="profiles.length || needsProfile || profile">
              {{activeMethod?.resource==='database'?t('原型数据库','Prototype database'):activeMethod?.resource==='model'?t('模型配置','Model profile'):t('生成器配置','Generator configuration')}}
              <select v-model="profile" @change="loadProfile" name="profile" data-test="profile">
                <option value="">{{needsProfile?t('请选择生成器配置','Select a generator configuration'):t('默认参数','Defaults')}}</option>
                <option v-if="profile && !selectedProfile" :value="profile" disabled>{{profile}} · {{t('不可用','Unavailable')}}</option>
                <option v-for="p in profiles" :key="p.name" :value="p.name" :disabled="!p.available">{{p.shared_name || p.name}}{{p.available?'':p.model_status==='invalid'?t(' · 校验失败',' · Invalid'):t(' · 缺失',' · Missing')}}</option>
              </select>
              <small v-if="selectedProfile?.shared_name && mode!=='property'">{{selectedProfile.model_id}}</small>
            </label>
            <p class="notice warn" v-if="model && !profiles.some(p=>p.available)">
              {{profiles.some(p=>p.shared_name)
                ?t('请在计算环境查看模型检查结果，补齐文件后重新识别。无需另建配置。','Review this model in Environments, add the missing files and rescan. The existing profile can be reused.')
                :t('请到计算环境配置结构生成器，核对所需权重。','Configure the generator and check its weights in Environments.')}} {{model}}
              <button type="button" class="link" @click="configure">{{t('配置此模型','Configure this model')}}</button>
            </p>
            <p class="notice warn" v-else-if="mismatch || (needsProfile && !selectedProfile)">
              {{t('请选择匹配的生成器配置，也可先保存草稿，再到「计算环境」配置结构生成器。','Select a matching generator configuration or save a draft and configure the generator in Environments.')}}
            </p>
            <label class="inline" v-if="structured && activeMethod?.input==='formula'">
              <input type="checkbox" v-model="taskInput" @change="toggleTaskIds">{{t('使用独立任务编号','Use explicit task IDs')}}
            </label>
          </template>
          <label v-if="!modern && !demo && !source?.stage">{{t('输入类型','Input source')}}
            <select v-model="profile" @change="legacyProfile">
              <option value="">{{t('通用随机搜索','General random search')}}</option>
              <option v-for="p in caps.profiles" :key="p.name" :value="p.name" :disabled="!p.available">
                {{p.name}} · {{t(...methodTitle(methodKey(p.generator)))}}
              </option>
            </select>
          </label>
          <label v-if="!demo && !source?.stage && (replaying || (!modern && !profile))">
            {{t('重放已生成的固定组成候选','Replay existing fixed-composition candidates')}}
            <select v-model="replay" name="replay" data-test="replay" :required="modern" @change="if(!modern) replaying=!!replay; if(replay) relax=true">
              <option value="">{{modern?t('选择来源实验','Choose an experiment'):t('不重放','No replay')}}</option>
              <option v-for="e in experiments.filter(e=>!e.task_run)" :key="e.id" :value="e.id">{{e.name}}</option>
            </select>
            <small v-if="experiments.some(e=>e.task_run)">{{t('对于独立任务，请在实验的结果分析中按组成选择候选，再重放或再弛豫。','For task-based experiments, select candidates by composition in Analysis to replay or refine them.')}}</small>
          </label>
          <template v-if="!unresolved">
            <PropertyTasks v-if="taskProfile && structured && mode==='property'" :key="model" v-model="tasks" :rules="conditions" :trial="trial"/>
            <TaskEditor v-else-if="taskProfile&&structured" v-model="tasks" :mode="mode" :trial="trial" :cell="activeMethod?.input==='cell'"/>
            <div class="notice" v-else-if="taskProfile">{{t('任务和组成由所选配置中的任务 YAML 提供。','Tasks and compositions come from the selected task YAML.')}}</div>
            <p v-else-if="source?.stage">{{simplePreview}} · {{source.options.num_structures}} {{t('个结构','structures')}}</p>
            <template v-else>
              <div class="formula-box">
                <label for="formula-list">{{t('研究体系','Chemical formulas')}}</label>
                <textarea id="formula-list" v-model="formulas" rows="2" name="formulas" data-test="formulas" required
                  :placeholder="t('每行一个化学式，或以逗号、空格分隔','One per line, comma or space separated')"></textarea>
                <div class="row wrap">
                  <label class="button ghost small" :title="t('CSV 必须包含 formula 列','CSV requires a formula column')">
                    <Icon name="plus" :size="16"/>{{t('导入 CSV','Import CSV')}}<input type="file" accept=".csv" @change="importCSV">
                  </label>
                  <span class="grow"/>
                  <button type="button" class="button ghost small" :disabled="busy || !systems.length" @click="inspectFormulas(true).catch(report)">{{t('检查输入','Check input')}}</button>
                </div>
              </div>
              <span v-if="duplicates && !showingInputs" class="notice warn">{{ t('检测到重复项','Duplicate inputs') }} · {{duplicates}}</span>
              <div v-if="checked.length && showingInputs && !plan" class="table-scroll group-table">
                <table>
                  <thead><tr><th>#</th><th>{{t('原文','Input')}}</th><th>{{demo?t('演示格式','Demo syntax'):t('归一化','Normalized')}}</th><th>{{ t('检查','Check') }}</th></tr></thead>
                  <tbody><tr v-for="(r,i) in reportRows" :key="i">
                    <td>{{i+1}}</td><td>{{r.input}}</td><td>{{r.formula||'—'}}</td>
                    <td><span :class="{'notice error':!r.formula}">{{!r.formula?t('无效','Invalid'):r.repeated?t('重复','Duplicate'):'✓'}}</span></td>
                  </tr></tbody>
                </table>
              </div>
            </template>
            <div class="row quantity">
              <label for="attempts">{{replaying?t('每体系候选上限','Candidate limit per system'):quantityName(method, taskProfile)}}</label>
              <input id="attempts" ref="quantity" v-model.number="fields.count" :readonly="!!source?.stage || trial" required type="number" min="1" name="num_structures" data-test="attempts">
            </div>
            <small class="quantity-hint">{{replaying?t('仅弛豫已有结构。','Relax existing structures only.'):method==='airss'
              ?t('失败尝试计入上限。','Failed attempts count toward this limit.')
              :t('实际可用的候选数可能少于请求数。','Fewer candidates may be available than requested.')}}</small>
            <small v-if="taskProfile && structured">{{t('共请求','Total requested')}} {{tasks.length}} × {{fields.count}} = {{tasks.length*fields.count}}</small>
            <small v-if="structured && method==='mattergen' && selectedModel">{{t('扩散总步数由模型固定为 1000。','The checkpoint fixes diffusion at 1000 steps.')}}</small>
          </template>
          <div class="editor-options">
            <button v-for="key in sections" type="button" :key="key" class="editor-option" :data-test="'open-'+key"
              :aria-expanded="drawer===key" aria-controls="parameter-drawer" @click="openDrawer(key)">
              <span>{{drawers[key]}}</span>
              <small :title="summaries[key]">{{summaries[key]}}</small>
              <Icon name="arrow" :size="16"/>
            </button>
          </div>
          <p v-if="demo" class="muted">{{ t('演示模式只生成模拟记录，无需计算环境。','Demo mode generates illustrative records only. No computation is started.') }}</p>
          <div v-if="modern && !unresolved" class="method-status row wrap">
            <template v-if="blockers.length">
              <Icon name="alert" :size="15"/>
              <span>{{t('需处理','Needs attention')}} · {{[...new Set(blockers.map(issueLabel))].join(' · ')}}</span>
            </template>
            <span v-else-if="!checks">{{t('检查中…','Checking…')}}</span>
            <span v-else-if="slurm && needsGpu && !nodeReport">{{t('GPU 需要在计算节点验证','Verify GPU on a compute node')}}</span>
            <span v-else-if="nodeWarning">{{nodeWarning}}</span>
            <span v-else-if="checks.checks.some(row=>row.required && row.state==='unknown' && !(row.action==='probe' && nodeReport))">{{t('请在计算环境中检查软件与依赖','Check software and dependencies in Environments')}}</span>
            <span v-else class="method-ready"><Icon name="check" :size="16"/>{{t('当前环境检查通过','Environment checks passed')}}</span>
            <span class="grow"/>
            <button type="button" class="link" :disabled="busy" @click="configure">{{t('前往配置','Configure environment')}}</button>
          </div>
          <footer class="row wrap generation-actions">
            <small class="method-totals">
              {{num(systemCount)}} {{taskProfile?t('个任务',systemCount===1?'task':'tasks'):t('个体系',systemCount===1?'system':'systems')}}
              <template v-if="fields.count && !replaying"> · {{quantityTotal(method)}} {{num(systemCount * fields.count)}}</template>
            </small>
            <span class="grow"/>
            <button class="button primary" type="button" :disabled="!connected || busy || waitingForCatalog || unresolved || loadingNode || (automatic && pending) || (drawer==='resources' && !!issue)" data-test="next" @click="preview">
              {{busy?t('处理中…','Working…'):t('检查并预览','Check & preview')}}<Icon name="right" :size="16"/>
            </button>
          </footer>
        </section>
      </div>
      <div v-if="overlay" class="drawer-scrim" @click="closeDrawer"></div>
      <aside v-show="drawer" id="parameter-drawer" class="parameter-drawer" role="dialog" :aria-modal="overlay"
        aria-labelledby="drawer-title" @keydown.esc.stop.prevent="closeDrawer" @keydown.tab="cycleDrawerFocus">
        <header class="row">
          <h2 id="drawer-title" tabindex="-1">{{drawer ? drawers[drawer] : ''}}</h2>
          <span class="grow"/>
          <button class="icon" type="button" data-test="close-drawer" :aria-label="t('关闭','Close')" @click="closeDrawer"><Icon name="close"/></button>
        </header>
        <div class="drawer-content">
          <section v-show="drawer==='generation'" data-drawer="generation" class="stack">
            <GeneratorParameters v-if="structured && descriptor && !unsupported" ref="generatorEditor"
              :key="editorRevision" :method="methodId" :rules="rules" :inputs="taskProfile?tasks.map(row=>row.text):systems"
              v-model="parameters"/>
            <div v-else-if="replaying || (profile && !(modern && selectedProfile?.seed))" class="notice">
              {{t('源文件保留在计算环境中，提交时校验。','Source files stay on the computing host and are checked before submission.')}}
            </div>
            <SeedEditor v-else-if="method==='airss' && !unresolved" ref="seedEditor" v-model="seed" :key="editorRevision" :draft="seedDraft" :formulas="systems" :defaults="caps.seed"
              :fields="airssFields"/>
          </section>
          <section v-show="drawer==='relaxation'" data-drawer="relaxation">
            <div class="row"><h2>{{ t('启用结构弛豫','Relax generated structures') }}</h2><span class="grow"></span>
              <ElSwitch v-model="relax" :disabled="!!replay" :aria-label="t('启用结构弛豫','Enable relaxation')"/>
            </div>
            <p v-if="relax && pressures.length" class="notice" :class="{warn:pressureMismatch}" data-test="pressure-comparison">
              {{t('生成压力','Generation pressure')}} {{pressures.join(' / ')}} GPa · {{t('弛豫压力','Relaxation pressure')}} {{params.pressure_gpa}} GPa
              {{pressureMismatch?t('两者不同，将分别使用。','The pressures differ and will be used independently.'):t('两者一致。','Both match.')}}
            </p>
            <div v-if="relax" class="fields space">
              <label>{{ t('计算后端','Backend') }}
                <select v-model="params.backend" name="backend">
                  <option v-for="b in caps.backends" :key="b" :value="b">{{b}}</option>
                </select>
              </label>
              <label>{{ t('弛豫模型','Relaxation model') }}
                <select v-model="params.model" name="model" required><option value="" disabled>{{t('请先配置弛豫模型','Configure a relaxation model first')}}</option>
                  <option v-for="m in models" :key="m" :value="m" :disabled="!!caps.model_backends?.[m] && caps.model_backends[m]!==params.backend">{{m}} {{caps.model_backends?.[m]}}</option></select>
              </label>
              <label>{{t('优化器','Optimizer')}}<select v-model="params.optimizer" name="optimizer"><option>FIRE</option><option>BFGS</option></select></label>
              <label>{{t('计算设备','Device')}}<select v-model="params.device" name="device"><option>cpu</option><option :disabled="params.backend==='ase'">cuda</option></select></label>
              <p class="notice warn" v-if="params.backend==='ase' && params.device!=='cpu'">{{ t('ASE 需要手动选择 CPU。','Choose CPU for ASE.') }}</p>
              <p class="notice warn" v-if="missingCuda">{{ t(
                '计算环境无法加载 libcudart.so。请先为 Symmetrix 加载匹配的 CUDA 运行库并重新检查，再用一个候选验证。',
                'Cannot load libcudart.so. Load the matching CUDA runtime for Symmetrix, check again and test one candidate first.'
              ) }}</p>
              <label>{{t('最大力阈值','Force tolerance')}} (eV/Å)<input v-model.number="params.fmax" name="fmax" type="number" step="any" min="0" required></label>
              <label>{{t('最大迭代数','Iteration limit')}}<input v-model.number="params.max_iterations" name="max_iterations" type="number" min="1" required></label>
              <label>{{t('外部压力','Pressure')}} (GPa)<input v-model.number="params.pressure_gpa" name="pressure_gpa" type="number" step="any" required></label>
              <label v-if="params.backend==='torch_sim'">{{t('弛豫批大小','Relaxation batch size')}}
                <input v-model.number="params.batch_size" name="batch_size" type="number" min="1" :max="separateRelaxation?undefined:1" required>
                <small v-if="!separateRelaxation">{{t('通用随机搜索逐个弛豫。批量弛豫请先生成，再重放。','General random search relaxes individually. Generate first, then replay for batches.')}}</small>
                <small v-else>{{t('每次最多处理','At most')}} {{Math.min(fields.chunk,params.batch_size,fields.count)}} {{t('个，受每批尝试数限制。','at once, limited by the chunk size.')}}</small>
              </label>
              <p class="notice warn" v-if="params.backend==='torch_sim'">{{t(
                '请先用一个候选核对 AP 的输出。部分 AP 版本在使用 torch_sim 时未在 RES 中写出收敛标记，这些结果将记为无效。',
                'Test one candidate first. Some AP torch_sim integrations omit the RES convergence flag. Such results are marked invalid.'
              )}}</p>
              <label>{{t('保留可用的弛豫轨迹','Keep available trajectories')}}<ElSwitch v-model="params.keep"/></label>
            </div>
            <p class="notice space" v-else>{{ t('只生成初始候选，不执行弛豫。','Generate initial candidates only.') }}</p>
          </section>
          <section v-show="drawer==='resources'" data-drawer="resources">
            <div class="stack" v-if="!demo">
              <label>{{ t('执行方式','Execution') }}
                <select v-model="slurm">
                  <option :value="false" :disabled="caps.slurm_only">{{ t('直接计算','Direct execution') }}</option>
                  <option :value="true">Slurm</option>
                </select>
              </label>
              <p v-if="slurm" class="notice warn">{{ t('当前只检查登录节点。可在下方选择「申请并检查计算节点」。','Current checks cover the login node. A separate compute-node check is available below.') }}</p>
              <p v-else-if="caps.supervisor==='session' && host?.kind==='ssh'" class="notice warn">{{ t('服务器可能在注销时终止进程。请先用短任务验证，或使用 Slurm。','Logout may end processes on this host. Test a short run first or use Slurm.') }}</p>
              <div class="chips" v-if="!modern"><span v-for="(ok,k) in caps.tools" :key="k" :class="{missing:!ok}">{{k}} {{ok?'✓':'—'}}</span></div>
            </div>
            <ResourceNode :node="node" :cpus="caps.cpus" :remote="host?.kind==='ssh'" :demo="demo" :slurm="slurm"
              :loading="loadingNode" :supported="supportsNode" :problem="nodeProblem" @refresh="refreshNode"/>
            <div v-if="canOptimize" class="row space">
              <h3>{{t('计算资源','Compute resources')}}</h3><span class="grow"></span>
              <div class="allocation-modes" role="group" :aria-label="t('配置方式','Allocation mode')">
                <button type="button" :aria-pressed="!automatic" :disabled="pending" @click="selectedAuto=false" data-test="mode-manual">{{t('手动配置','Manual')}}</button>
                <button type="button" :aria-pressed="automatic" @click="selectedAuto=true" data-test="mode-auto">{{t('自动优化','Automatic')}}</button>
              </div>
            </div>
            <div v-if="automatic" class="fields space">
              <label>CPU {{t('总核数上限','core budget')}}<input type="number" min="1" max="65536" v-model.number="cpu" required name="cpu_budget" data-test="auto-cpus">
                <small>{{t('整个实验可同时使用的逻辑核数。','Maximum logical CPUs across all workers.')}}</small>
              </label>
              <label v-if="params.device==='cuda'">GPU {{t('总卡数上限','card budget')}}<input type="number" min="1" :max="multiGpu ? cpu : 1" v-model.number="cards" required name="gpu_budget" data-test="auto-gpus">
                <small v-if="multiGpu">{{t('多卡验证中，每卡一个进程，按同一型号独立排队。','Experimental multi-GPU mode queues one worker per matching card.')}}</small>
                <small v-else>{{t('当前环境使用一张可见 GPU。','This environment uses one visible GPU.')}}</small>
              </label>
              <DurationField v-model="fields.timeout" :label="t('候选超时','Candidate timeout')"/>
              <DurationField v-model="fields.total" optional :label="t('每体系累计时限','Time limit per system')"/>
            </div>
            <ResourceControls v-else v-model="fields" v-model:advanced="advanced" v-model:original="original"
              :view="view" :task="taskProfile" :slurm="slurm" :relax="relax" :simple="simple" :copied="!!source" :supports-cap="supportsCap"/>
            <template v-if="slurm">
              <h3 class="section-title">Slurm · {{needsGpu?t('GPU 任务','GPU task'):t('CPU 任务','CPU task')}}</h3>
              <SlurmSelector :form="resources" limits/>
              <p v-if="automatic" class="muted space">{{t('系统根据分区的内存限制分配 CPU。内存和时限按每个数组任务申请。','CPU allocation accounts for partition memory limits. Memory and time are per array task.')}}</p>
              <p v-else class="muted space">{{t('每任务 CPU 留空时匹配线程预算。内存和作业时限按每个数组任务申请。','Blank CPU requests match the thread budget. Memory and time limits apply per array task.')}}</p>
              <div class="notice row wrap space">
                <span class="grow">{{t('可选。','Optional. ')}}{{probeMessage(probeOptions)}}</span>
                <button type="button" class="button small" :disabled="busy||!caps.tools.srun||!!resources.issue" @click="checkNode">
                  {{t('申请并检查计算节点','Request and check compute node')}}
                </button>
              </div>
              <small v-if="!caps.tools.srun">{{t('计算端未找到 srun，无法申请节点检查。','Node checks require srun on the computing host.')}}</small>
              <template v-if="nodeReport">
                <p class="space">{{nodeReport.node}} · {{nodeReport.job}} · Python {{nodeReport.python}} · Core {{nodeReport.core}}</p>
                <p>CPU {{nodeReport.cpus}} · GPU {{nodeReport.visible_gpus??(needsGpu?t('未验证','Not verified'):t('未申请','Not requested'))}}</p>
                <p v-if="nodeWarning" class="notice warn">{{nodeWarning}}</p>
                <p v-if="nodeReport.storage" class="notice" :class="{warn:!nodeReport.storage.shared}">
                  {{nodeReport.storage.shared?t('共享目录可读写','Shared directory verified'):t('计算节点无法读写此共享目录','Shared directory unavailable on compute node')}}
                  <code>{{nodeReport.storage.path}}</code>
                </p>
                <div class="chips space">
                  <span v-for="row in nodeReport.checks?.filter(blocked)" :key="row.component+row.key" class="missing">{{row.group==='generators'?methodName:generatorNames[row.component]||row.component}} · {{issueLabel(row)}}</span>
                  <span v-for="(available,key) in {...nodeReport.tools,...nodeReport.models}" :key="key" :class="{missing:!available}">{{key}} {{available?'✓':'—'}}</span>
                </div>
                <pre class="code">{{JSON.stringify(nodeReport.packages,null,2)}}</pre>
              </template>
            </template>
            <CalibrationPanel v-if="automatic" :request="request" :systems="systemCount" :problem="issue" :busy="busy || loadingNode"
              v-model:id="calibrationId" v-model:accepted="accepted" v-model:pending="pending"
              v-model:original="calibratedSettings" :before-start="checkCalibration" @review="preview"/>
            <ResourceSummary v-if="!automatic && !plan" class="space" :view="view" :estimate="estimate" :fields="fields" :settings="settings" :task="taskProfile" :demo="demo"/>
            <p v-if="issue" class="notice error space" role="alert">{{issue}}</p>
          </section>
          <section v-show="drawer==='storage'" data-drawer="storage">
            <StoragePicker v-if="customStorage" ref="picker" v-model="storage" :name="name" :id="uid"/>
            <p v-else class="notice">{{t('当前使用默认目录。升级计算端后可以自选保存位置。','Using default storage. Upgrade the computing agent to choose a folder.')}} <code>{{caps.workspace}}</code></p>
          </section>
        </div>
        <footer class="row">
          <small v-if="failure" class="drawer-error">{{failure}}</small>
          <span class="grow"/>
          <button class="button primary" type="button" @click="closeDrawer">{{t('完成','Done')}}</button>
        </footer>
      </aside>
      <section v-if="plan" class="stack review" data-test="review">
        <div class="review-heading">
          <h1 tabindex="-1">{{t('核对计算配置','Review configuration')}}</h1>
          <span>{{t('预检通过。尚未启动计算。','Preflight passed. No job has started.')}}</span>
        </div>
        <h2>{{settings.name}}</h2>
        <dl class="summary">
          <dt>{{label('environments')}}</dt><dd>{{demo?t('演示环境','Demo mode'):host?.name}} {{slurm?'· Slurm':''}}</dd>
          <dt>{{t('生成方法','Generation method')}}</dt><dd>{{methodName}}</dd>
          <template v-if="replaying">
            <dt>{{t('来源实验','Source experiment')}}</dt><dd>{{generationSummary}}</dd>
          </template>
          <template v-else-if="profile">
            <dt>{{t('生成器配置','Generator profile')}}</dt>
            <dd>{{selectedProfile?.shared_name || profile}}<template v-if="model && model!==profile && mode!=='property'"> · {{model}}</template></dd>
          </template>
          <dt>{{t('弛豫','Relaxation')}}</dt><dd>{{relax?(params.backend==='symmetrix'?'Symmetrix':params.backend):'—'}}</dd>
          <template v-if="relax">
            <dt>{{t('弛豫模型','Relaxation model')}}</dt><dd>{{params.model}}</dd>
            <dt>{{t('优化器','Optimizer')}}</dt><dd>{{params.optimizer}}</dd>
            <dt>{{t('力收敛阈值','Force threshold')}}</dt><dd>{{params.fmax}} eV/Å</dd>
            <dt>{{t('最大迭代数','Iteration limit')}}</dt><dd>{{num(params.max_iterations)}}</dd>
            <dt>{{t('外部压力','Pressure')}}</dt><dd>{{params.pressure_gpa}} GPa</dd>
          </template>
        </dl>
        <TargetSummary :generation="settings.generation"/>
        <template v-if="plan.resources.automatic">
          <div v-if="slurm" class="row wrap">
            <span>{{t('分区','Partition')}} · {{schedulerData.partition || t('集群默认','Cluster default')}}</span>
            <span>{{t('账户','Account')}} · {{schedulerData.account || t('集群默认','Cluster default')}}</span>
            <span v-if="schedulerData.gres" :title="'GRES · '+schedulerData.gres">GPU · {{describeGres(String(schedulerData.gres))}}</span>
          </div>
          <AutomaticSummary :budget="plan.resources"/>
          <p>{{taskProfile ? t('独立任务 ID','Task IDs') : t('标准化体系','Normalized systems')}} · {{plan.systems.join(' · ')}}</p>
        </template>
        <ResourceSummary v-else :view="view" :estimate="estimate" :plan="plan" :fields="fields" :settings="settings" :task="taskProfile" :demo="demo"/>
        <p v-if="plan.normalized.length>plan.systems.length" class="notice warn">{{ t('已合并重复项','Merged duplicates') }} · {{plan.normalized.length-plan.systems.length}}</p>
        <div v-if="plan.experiment_dir" class="readout">
          <span>{{t('实际保存目录','Experiment folder')}}</span>
          <div>
            <code>{{plan.experiment_dir}}</code>
            <small>{{t('可读写','Read & write')}} · {{bytes(destination?.free_bytes)}} {{t('可用','free')}}
              <template v-if="slurm"> · {{nodeReport?.storage?.shared?t('计算节点已验证','Compute node verified'):t('仅检查了登录节点','Login host checked only')}}</template>
            </small>
          </div>
        </div>
        <details :open="!plan.experiment_dir">
          <summary>{{t('运行和结构文件目录','Run and output folders')}}</summary>
          <div class="run-paths">
            <span>{{t('控制目录','Run directory')}}</span><code>{{plan.run_dir}}</code>
            <span>{{t('结构目录','Output directory')}}</span><code>{{plan.output_dir}}</code>
          </div>
        </details>
        <details v-if="plan.seed">
          <summary>{{t('第一个体系的最终种子文件','Final seed for the first system')}}</summary>
          <pre class="code">{{plan.seed}}</pre>
        </details>
        <details><summary>{{ t('完整设置及配置摘要','All settings and configuration hash') }}</summary><pre class="code">{{JSON.stringify(settings,null,2)}}{{'\n'}}{{plan.config_hash}}</pre></details>
        <footer class="row wrap form-actions">
          <button type="button" class="button" :disabled="busy" data-test="edit" @click="edit"><Icon name="back" :size="16"/>{{t('返回修改','Back to edit')}}</button>
          <span class="grow"/>
          <button type="button" class="button primary" :disabled="busy || !connected || !!issue" data-test="submit" @click="submit">
            {{busy?t('处理中…','Working…'):demo?t('启动演示','Start demo'):t('确认并提交','Confirm and submit')}}
          </button>
        </footer>
      </section>
    </form>
    <ElDialog v-model="leaving" :title="t('离开新建实验？','Leave this experiment?')" width="min(490px,94vw)" append-to-body>
      <p>{{canSaveDraft ? t('尚有未保存的修改。保存后可在「计算环境 → 结构搜索」中继续编辑。','Save your changes to resume from Environments → Structure search.')
        :t('尚有未保存的修改。离开将丢失这些内容。','Leaving will discard your unsaved changes.')}}</p>
      <p v-if="failure" class="notice error space">{{failure}}</p>
      <template #footer>
        <div class="row wrap leave-actions">
          <button class="button" :disabled="busy" @click="leaving=false">{{t('继续编辑','Keep editing')}}</button>
          <button class="button" :disabled="busy" data-test="discard" @click="leave(false)">{{t('放弃更改','Discard changes')}}</button>
          <button v-if="canSaveDraft" class="button primary" :disabled="busy" data-test="save-leave" @click="leave(true)">{{t('保存草稿并离开','Save draft & leave')}}</button>
        </div>
      </template>
    </ElDialog>
    <ElDialog v-model="saving" :title="t('保存参数模板','Save template')" width="min(440px,94vw)" append-to-body>
      <label>{{t('模板名称','Template name')}}<input v-model="templateName" maxlength="120"></label>
      <button class="button primary space" :disabled="!templateName.trim()" @click="save">{{t('保存','Save')}}</button>
    </ElDialog>
  </template>
</template>

<style scoped>
.review { gap: 16px; container-type: inline-size }
.review-heading { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; justify-content: space-between }
.review-heading span { color: var(--muted); font-size: 13px }
.review :is(.readout,.run-paths) { display: grid; grid-template-columns: minmax(96px, 18%) minmax(0, 1fr); gap: 7px 12px; color: var(--muted); font-size: 13px }
.run-paths { margin-top: 10px }
.readout small { display: block; margin-top: 3px }
.review details { border-top: 1px solid var(--rule); padding-top: 13px }
.review pre.code { margin-bottom: 0 }
@container (max-width: 450px) {
  .review :is(.readout,.run-paths) { grid-template-columns: minmax(0,1fr); gap: 3px }
  .run-paths span:not(:first-child) { margin-top: 6px }
}
.allocation-modes { display: flex; gap: 2px; background: var(--segment); padding: 3px; border-radius: 9px }
.allocation-modes button { border: 1px solid transparent; background: transparent; color: var(--muted); padding: 6px 12px; border-radius: 7px; font-size: 13px }
.allocation-modes button[aria-pressed=true] { background: var(--raised); color: var(--ink); border-color:var(--edge); box-shadow:0 1px 2px #0000000a }
</style>
