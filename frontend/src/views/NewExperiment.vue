<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { ElDialog, ElMessage, ElSwitch } from 'element-plus'
import { api, newId } from '../api'
import type { Catalog, CheckReport, Experiment, Generation, NodeSnapshot, Plan, Settings, StorageInfo, Target } from '../api/types'
import { bytes, label, num, t } from '../locales'
import { capabilities, config, connect, connected, demo, draft, environment, experiments, failure, go, host, initialMethod, loadList, report } from '../stores/workspace'
import ResourceControls from '../components/ResourceControls.vue'
import DurationField from '../components/DurationField.vue'
import CalibrationPanel from '../components/CalibrationPanel.vue'
import AutomaticSummary from '../components/AutomaticSummary.vue'
import ResourceNode from '../components/ResourceNode.vue'
import ResourceSummary from '../components/ResourceSummary.vue'
import { cpuLimit, estimateResources, resourceProblem, type ResourceFields } from '../components/resourcePlan'
import SeedEditor from '../components/SeedEditor.vue'
import StoragePicker from '../components/StoragePicker.vue'
import Icon from '../components/Icon.vue'

import GeneratorParameters from '../components/GeneratorParameters.vue'
import MethodMenu from '../components/MethodMenu.vue'
import ApplyTemplate from '../components/ApplyTemplate.vue'
import { controls, keyOf, methodByKey, methodKey, methods, methodTitle, parameterDefaults, restoredParameters, restoreStep, templateMethod } from '../components/methods'
import { quantityName, quantityTotal } from '../components/parameterText'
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
const steps = computed(() => [label('environments'), t('结构生成', 'Structure generation'), t('弛豫与资源', 'Relaxation & resources'), t('确认提交', 'Review')])
const step = ref(restoreStep(stored))
const requested = initialMethod.value
initialMethod.value = ''
const plan = shallowRef<Plan>()
const busy = ref(false)
const envChoice = ref(environment.value)
const storage = ref(stored?.storage??'')
const customStorage = !demo.value && caps?.features?.includes('storage')
const picker = ref<InstanceType<typeof StoragePicker>>()
const destination = shallowRef<StorageInfo>()
watch(envChoice, () => { storage.value = ''; destination.value = undefined })
const name = ref(stored?stored.settings.name:source?.name ? source.name + (source.stage ? t(' 再弛豫', ' refinement') : t(' 副本', ' copy')) : '')
const formulas = ref(stored?.formulas??source?.formulas?.join('\n')??'')
const seed = ref(stored?.seed??source?.seed ?? caps?.seed ?? '')
const seedDraft = ref<SavedForm['seedDraft']>(stored?.seedDraft)
const profile = ref(source?.profile || '')
const replay = ref(source?.replay || '')
const replaying = ref(!!source?.replay || stored?.target?.operation === 'replay')
const modern=!!caps?.features?.includes('generator_forms')&&!demo.value
const catalog=shallowRef<Catalog>()
const loadingCatalog = ref(false)
const waitingForCatalog = computed(() => modern && !catalog.value && (step.value === 1 || step.value === 2))
const checks=shallowRef<CheckReport>()
const method=ref(source?.generation?.name??caps?.profiles.find(p=>p.name===profile.value)?.generator??'airss')
const mode=ref(source?.generation?.mode ?? source?.generation?.tasks?.[0]?.generation_mode ?? 'formula')
const parameters=ref<Generation['parameters']>({...source?.generation?.parameters})
const tasks=ref<TaskRow[]>(stored?.tasks??editTasks(source?.generation?.tasks||[]))
const taskInput=ref(stored?.taskInput??!!source?.generation?.tasks)
const unresolved = ref(modern && !!source && templateMethod(source, caps?.profiles) === 'unknown')
const descriptor=computed(()=>catalog.value?.generators[method.value])
const rules = computed(() => controls(descriptor.value, mode.value))
const methodId = computed(() => source?.stage ? 'stage' : replaying.value ? 'replay' : unresolved.value ? 'unknown' : methodKey(method.value,mode.value))
const methodName = computed(() => t(...methodTitle(methodId.value)))
const activeMethod = computed(() => methodByKey(methodId.value))
const supported = computed(() => methods.filter(m => catalog.value?.generators[m.name]?.modes.includes(m.mode)).map(keyOf))
const editorRevision = ref(0)
const generatorEditor = ref<InstanceType<typeof GeneratorParameters>>()
const profiles=computed(()=>catalog.value?.profiles.filter(p=>p.generator===method.value&&p.mode===mode.value)||[])
const selectedProfile=computed(()=>profiles.value.find(p=>p.name===profile.value))
const profileInfo=computed(()=>caps?.profiles.find(p=>p.name===profile.value))
const taskProfile=computed(()=>!replaying.value&&(modern&&method.value!=='airss'?taskInput.value:profileInfo.value?.kind==='task'))
const separateRelaxation = computed(() => replaying.value || method.value!=='airss'|| (!!profileInfo.value && profileInfo.value.generator !== 'airss'))
const structured=computed(()=>modern&&!unresolved.value&&!replaying.value&&method.value!=='airss')
const generation=computed<Generation|undefined>(()=>{
  if(!structured.value)return
  const fields={...parameters.value}
  if(mode.value!=='chemical_system')delete fields.diffusion_guidance_factor
  return {name:method.value,mode:mode.value,parameters:fields,...(taskProfile.value?{tasks:taskRows(tasks.value,mode.value)}:{})}
})
function loadProfile() {
  seedDraft.value = undefined
  const preset = selectedProfile.value
  if (method.value === 'airss') {
    seed.value = preset?.seed ?? caps?.seed ?? ''
    parameters.value = {}
  } else parameters.value = { ...parameterDefaults(rules.value), ...preset?.parameters }
  const hasConditions = tasks.value.length > 1 || tasks.value.some(row => row.text.trim() || row.id !== 'task-1')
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
let beforeReplay = false

function chooseMethod(key: string) {
  if (key === methodId.value || source?.stage) return
  const next = methodByKey(key)
  if (key !== 'replay' && (!next || !supported.value.includes(key))) return
  remembered.set(methodId.value, {
    seedDraft: seedEditor.value?.snapshot(),
    profile: profile.value, seed: seed.value, tasks: tasks.value, taskInput: taskInput.value,
    parameters: parameters.value, count: fields.value.count, replay: replay.value,
  })
  if (replaying.value) relax.value = beforeReplay
  if (!next) {
    beforeReplay = relax.value
    relax.value = true
  }
  unresolved.value = false
  replaying.value = !next
  method.value = next?.name ?? 'airss'
  mode.value = next?.mode ?? 'formula'
  const previous = remembered.get(key)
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
    loadProfile()
  }
  failure.value = ''
  checked.value = []
}

function applyTemplate(value: { count: number; seed?: string; parameters?: Generation['parameters'] }) {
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
    if (needs) result[keyOf(item)] = t('尚未登记匹配资源','No matching registration')
    else if (rows.some(row => blocked(row) && (!row.profile || row.profile === profile.value)))
      result[keyOf(item)] = t('有必需组件缺失','Required components missing')
  }
  return result
})
const unsupported = computed(() => structured.value && !!catalog.value && (
  !supported.value.includes(methodId.value) || Object.keys(parameters.value).some(k => !Object.hasOwn(rules.value, k))
))
const mismatch = computed(() => modern && !!catalog.value && !!profile.value && !selectedProfile.value?.available)
const sheet = computed(() => step.value === 1 && !source?.stage && (modern || demo.value))
function legacyProfile() {
  unresolved.value = false
  method.value = profileInfo.value?.generator ?? 'airss'
  mode.value = method.value === 'airss' ? 'formula' : ''
  replay.value = ''
  replaying.value = false
}
function openSave() {
  if (step.value === 1 && quantity.value && !quantity.value.reportValidity()) return
  if (step.value === 1 && !checkControls()) return
  templateName.value = name.value
  saving.value = true
}
function checkControls() {
  if (seedEditor.value && !seedEditor.value.validate()) {
    report(Error(t('请修正种子参数','Review the seed parameters')))
    return false
  }
  if (generatorEditor.value && !generatorEditor.value.validate()) {
    report(Error(t('请修正标记的生成参数。','Check the highlighted generation parameters.')))
    return false
  }
  return true
}
const systems = computed(() => formulas.value.split(/[\s,，;；]+/).filter(Boolean))
const checked = shallowRef<(string | null)[]>([])
watch(formulas, () => { checked.value = [] })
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
const scheduler = reactive<Record<string, string | number>>({
  partition: '', account: '', time_limit: '', memory: '', gres: '', cpus_per_task: '', ...defaults?.slurm, ...source?.slurm,...stored?.scheduler,
})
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
const schedulerKeys = computed(() => Object.keys(scheduler).filter(key => !automatic.value ||
  (key !== 'cpus_per_task' && (key !== 'gres' || params.device === 'cuda'))))
const schedulerData = computed(() => Object.fromEntries(schedulerKeys.value.filter(k => scheduler[k] !== '').map(k => [k,scheduler[k]])))
type NodeReport = Pick<NonNullable<typeof caps>, 'python' | 'core' | 'cpus' | 'tools' | 'models' | 'packages'> & {
  node: string; job: string; visible_gpus: number | null; checks?: CheckReport['checks']
  storage?: { path: string; shared: boolean }
}
const nodeReport = shallowRef<NodeReport>()
const missingCuda = computed(() => params.backend === 'symmetrix' && params.device === 'cuda'
  && (slurm.value ? nodeReport.value : caps)?.tools['libcudart.so'] === false)
const probeOptions = computed(() => Object.fromEntries(['partition', 'account', 'gres']
  .filter(key => schedulerData.value[key]).map(key => [key, schedulerData.value[key]])))
let probeVersion = 0
watch([probeOptions, storage, slurm, environment], () => {
  probeVersion++
  nodeReport.value = undefined
}, { flush: 'sync' })
async function checkNode() {
  if (busy.value || !confirm(t('使用当前分区、账户和 GPU 配额，申请 1 个 CPU，最多 1 分钟。继续？',
    'Allocate 1 CPU for up to 1 minute with the selected partition, account and GPU resources?')+'\n'+JSON.stringify(probeOptions.value))) return
  busy.value = true
  const version = ++probeVersion
  try {
    const result = await api<NodeReport>(`/environments/${environment.value}/probe`, {
      confirmed: true, slurm: probeOptions.value, ...(modern ? {target:target.value} : {}), ...(customStorage ? { storage: storage.value } : {}),
    })
    if (version === probeVersion) nodeReport.value = result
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
  // A restored draft can open step 3 before its formulas have been normalized.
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
const issue = computed(() => automatic.value && params.device === 'cuda' && cards.value > 1 && !multiGpu.value
  ? t('当前环境尚未开放自动多卡。请将 GPU 总卡数设为 1。', 'Automatic multi-GPU runs are unavailable here. Set the GPU budget to 1.')
  : resourceProblem(effective.value, settings.value, view.value, t))
const request = computed(() => ({
  environment: id, id: uid.value,
  settings: modern ? { ...settings.value, check_environment: true } : settings.value,
  ...(customStorage ? { storage: storage.value } : {}),
  ...(!automatic.value && !slurm.value && supportsCap && fields.value.cap !== '' ? { cpu_budget: fields.value.cap } : {}),
}))

let revision = 0
let nodeVersion = 0
function invalidate() {
  revision++
  plan.value = undefined
  if (step.value === 3) step.value = 2
}
watch([request, () => fields.value.cap, environment, envChoice, connected, capabilities, hostLimit, runtime], invalidate, { flush: 'sync' })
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
watch(step, current => {
  if (current === 2) void refreshNode()
  else { nodeVersion++; loadingNode.value = false }
}, { immediate: true })

const duplicates = computed(() => systems.value.length - new Set(systems.value).size)
const simplePreview = computed(() => taskProfile.value?tasks.value.slice(0,8).map(r=>r.id).join(" · "):systems.value.length > 8 ? systems.value.slice(0, 8).join(' · ') + ' …' : systems.value.join(' · '))
const target=computed<Target>(()=>({
  generator:method.value,mode:mode.value,operation:replaying.value?'replay':relax.value?'search':'generate',
  backend:params.backend,device:params.device.split(':')[0],model:params.model,profile:profile.value,slurm:slurm.value,gres:String(schedulerData.value.gres||''),
}))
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
    if (requested && !source && !stored) chooseMethod(requested)
    if (source?.generation && !unresolved.value && selectedProfile.value?.available !== false && descriptor.value) {
      parameters.value = restoredParameters(methodId.value, rules.value, parameters.value, selectedProfile.value?.parameters)
    }
    if(source && !source.generation && profile.value){
      const preset=info.profiles.find(p=>p.name===profile.value)
      if(preset?.available && templateMethod(source, info.profiles) !== 'unknown'){
        unresolved.value = false
        method.value=preset.generator;mode.value=preset.mode
        if(method.value!=='airss')loadProfile()
        else if(!source?.seed&&preset.seed)seed.value=preset.seed
      }
    }
    if (unresolved.value && step.value === 2) step.value = 1
    await diagnose()
  } catch(e){if(!closed)report(e)}
  finally { loadingCatalog.value = false }
}
onMounted(loadCatalog)
onBeforeUnmount(()=>{closed=true;current++;clearTimeout(timer)})
async function saveDraft(configure=false){
  if(busy.value||id!==environment.value)return
  busy.value=true
  try {
    if(!trial){
      const pendingSeed = seedEditor.value ? seedEditor.value.snapshot() : seedDraft.value
      const data:SavedForm={settings:settings.value,formulas:formulas.value,params:{...params,...threads.value},scheduler,
        ...(methodId.value==='airss.formula'?{seed:seed.value,seedDraft:pendingSeed}:{}),
        flowVersion:2,step:Math.min(step.value,2),uid:uid.value,
        storage:storage.value,target:target.value,tasks:tasks.value,taskInput:taskInput.value,
        ...(fields.value.cap !== '' ? {cpuBudget: fields.value.cap} : {})}
      if (data.settings.optimization && calibrationId.value && (pending.value || accepted.value)) {
        data.settings = { ...settings.value, optimization: { ...data.settings.optimization, calibration_id: calibrationId.value } }
      }
      await api(url+'/draft',data)
    }
    if(closed)return
    if(configure){returnToSetup.value={environment:id,target:target.value};go('environments')}
    else ElMessage.success(t('草稿已保存在本机','Draft saved locally'))
  } catch(e){report(e)}
  finally{busy.value=false}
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
async function inspectFormulas() {
  const previous = systems.value
  const rows = await api<(string | null)[]>('/formulas/validate', { environment: environment.value, formulas: systems.value })
  if (previous !== systems.value) throw Error(t('化学式已变化，请重新检查。', 'Formula input changed. Check again.'))
  checked.value = rows
  if (rows.includes(null)) throw Error(t('请修正标记的无效化学式。', 'Correct the flagged formulas.'))
}
async function next() {
  if (busy.value || (step.value === 2 && pending.value && automatic.value)) return
  failure.value = ''
  busy.value = true
  const started = revision
  try {
    if (step.value === 0 && envChoice.value !== environment.value) {
      await connect(envChoice.value)
      return
    }
    if (step.value === 0 && !name.value.trim()) throw Error(t('请填写实验名称', 'Enter an experiment name'))
    if (step.value === 0 && picker.value) destination.value = await picker.value.check()
    if (waitingForCatalog.value) return
    if ((step.value === 1 || step.value === 2) && unresolved.value) {
      throw Error(t('请先选择此模板使用的生成方法。','Choose a generation method for this template.'))
    }
    if (step.value === 1 && !checkControls()) return
    if (step.value === 1) seedDraft.value = undefined
    if ((step.value === 1 || step.value === 2) && (unsupported.value || mismatch.value)) {
      throw Error(t('当前环境不支持已保存的方法、参数或登记配置。请更换配置或升级计算端。','Saved controls or registration unavailable. Choose another registration or upgrade the agent.'))
    }
    if (step.value === 1 && replaying.value && !replay.value) throw Error(t('请选择重放来源','Choose a replay source'))
    if (source?.generation && !modern) throw Error(t('此模板需要新版 Linux 计算端','Upgrade the Linux core for this template'))
    if (step.value===1 && modern && taskProfile.value && structured.value) {
      if(mode.value!=='unconditional'&&tasks.value.some(r=>!r.text.trim()))throw Error(t('请填写每个任务的条件','Enter conditions for every task'))
      if(mode.value==='chemical_system'&&taskRows(tasks.value,mode.value).some(r=>{
        const elements=r.conditions.elements||[]
        return !elements.length||elements.length!==new Set(elements).size||elements.some(e=>!/^[A-Z][a-z]?$/.test(e))
      }))throw Error(t('请用空格或逗号分隔元素符号，元素不能重复','Use distinct element symbols separated by spaces or commas'))
      if(!tasks.value.length||new Set(tasks.value.map(r=>r.id)).size!==tasks.value.length||tasks.value.some(r=>!/^[A-Za-z0-9][A-Za-z0-9_.()-]*$/.test(r.id)))throw Error(t('请检查任务编号，不能重复或留空','Check for duplicate or invalid task IDs'))
    }
    if((step.value===1||step.value===2) && trial && (systemCount.value!==1 || fields.value.count!==1))throw Error(t('试算只允许 1 个任务和 1 个候选','Trials require one task and one candidate'))
    if (step.value === 1 && !taskProfile.value && !systems.value.length) throw Error(t('请输入化学式', 'Enter chemical formulas'))
    if (step.value === 1 && !taskProfile.value) await inspectFormulas()
    const data = request.value
    const version = revision
    if (step.value === 2) {
      if (modern && needsProfile.value && !selectedProfile.value?.available) {
        throw Error(t('请返回结构生成页选择已登记的资源。','Select a registered resource under Structure generation.'))
      }
      if (loadingNode.value) return
      if (issue.value) throw Error(issue.value)
      if(modern){
        clearTimeout(timer)
        const result=await diagnose()
        if(version!==revision || closed || checks.value!==result)throw Error(t('设置已变化，请重新检查','Settings changed. Recheck.'))
        const missing=result.checks.filter(blocked)
        if(missing.length)throw Error(t('请先补齐计算环境','Resolve missing components')+' · '+missing.map(issueLabel).join(', '))
      }
      if(slurm.value && nodeReport.value?.checks?.some(blocked)){
        throw Error(t('计算节点检查发现必需组件缺失，请修复并重新检查。','Resolve the missing compute-node requirements and recheck.'))
      }
      if (slurm.value && nodeReport.value?.storage?.shared === false) {
        throw Error(t('计算节点无法访问指定目录，请改选共享目录或重新检查。','Choose a shared folder or recheck the compute node.'))
      }
      if (customStorage) {
        const result = await api<StorageInfo>(`/environments/${environment.value}/storage/check`, { path: storage.value })
        if (version !== revision) return
        destination.value = result
      }
      const result = await api<Plan>('/experiments/validate', data)
      if (version !== revision) return
      if (result.id !== data.id || !result.preview) throw Error(t('预检结果不匹配，请重试。','Preflight mismatch. Validate again.'))
      plan.value = result
      if (issue.value) {
        const message = issue.value
        plan.value = undefined
        throw Error(message)
      }
    } else if (step.value === 3) {
      if (!plan.value || issue.value) {
        invalidate()
        return
      }
      if(trial&&!confirm(t('确认启动独立的单样本试算并使用所示资源？','Start this independent one-sample trial using the shown resources?')))return
      const entry = await api<Experiment>('/experiments', { ...data, preview: plan.value.preview })
      if (version !== revision) return
      if(modern&&!trial){
        const saved=await api<SavedForm|undefined>(url+'/draft').catch(()=>undefined)
        if(saved?.uid===uid.value)await api(url+'/draft',{}).catch(report)
      }
      await loadList()
      go('experiments', entry.id)
      ElMessage.success(t('实验已登记', 'Experiment registered'))
      return
    }
    step.value++
    window.scrollTo(0, 0)
  } catch (error) {
    if (started !== revision && step.value >= 2) return
    if (step.value === 3 && /preview|configuration changed|budget|allocation/i.test(String(error))) invalidate()
    report(error)
  } finally { busy.value = false }
}
function back(to: number) {
  if (to < step.value && !busy.value) {
    if (seedEditor.value) seedDraft.value = seedEditor.value.snapshot()
    plan.value = undefined
    step.value = to
    failure.value = ''
  }
}
</script>
<template>
  <div v-if="!caps || !connected" class="card empty">
    <button class="button primary" @click="go('environments')">{{ t('请先连接计算环境','Connect a computing environment') }}</button>
  </div>
  <template v-else>
    <div class="notice warn" v-if="trial">{{t('单样本试算 · 将创建独立实验，确认后才申请资源。','One-sample trial · A separate experiment. No allocation until confirmed.')}}</div>
    <div class="steps card">
      <button v-for="(s,i) in steps" :key="i" @click="back(i)" :title="s" :aria-current="i===step?'step':undefined" :disabled="i>=step" :class="{current:i===step,complete:i<step}">
        <span><Icon v-if="i<step" name="check" :size="16"/><template v-else>{{i+1}}</template></span>{{s}}
      </button>
    </div>
    <div class="wizard" :class="{'wide-wizard':step===1}">
      <form class="card padded" :class="{'generation-form':sheet}" @submit.prevent="next">
        <section v-if="step===0">
          <h2>{{ t('选择计算环境','Select a computing environment') }}</h2>
          <div class="stack">
            <label>{{ t('实验名称','Experiment name') }}
              <input v-model="name" required maxlength="150" :placeholder="t('例如：硅的结构搜索','e.g. Silicon search')" data-test="name">
            </label>
            <label>{{ label('environments') }}
              <select v-model="envChoice">
                <option v-for="e in config?.environments" :key="e.id" :value="e.id">{{ e.kind==='demo'?t('演示环境','Demo mode'):e.name }}</option>
              </select>
            </label>
            <div v-if="envChoice!==environment" class="notice warn">{{ t('切换后将使用目标环境重新初始化表单。','Switching resets the form to the target environment defaults.') }}</div>
            <template v-else-if="!demo">
              <StoragePicker v-if="customStorage" ref="picker" v-model="storage" :name="name" :id="uid"/>
              <p v-else class="notice">{{t('当前使用默认目录。升级计算端后可以自选保存位置。','Using default storage. Upgrade the computing agent to choose a folder.')}} <code>{{caps.workspace}}</code></p>
              <label>{{ t('执行方式','Execution') }}
                <select v-model="slurm">
                  <option :value="false" :disabled="caps.slurm_only">{{ t('直接计算','Direct execution') }}</option>
                  <option :value="true">Slurm</option>
                </select>
              </label>
              <p v-if="slurm" class="notice warn">{{ t('当前检查的是登录节点。可在第 3 步单独申请计算节点检查。','Current checks cover the login node. Step 3 offers a separate compute-node check.') }}</p>
              <p v-else-if="caps.supervisor==='session' && host?.kind==='ssh'" class="notice warn">{{ t('服务器可能在注销时终止进程。请先用短任务验证，或使用 Slurm。','Logout may end processes on this host. Test a short run first or use Slurm.') }}</p>
              <div class="chips" v-if="!modern"><span v-for="(ok,k) in caps.tools" :key="k" :class="{missing:!ok}">{{k}} {{ok?'✓':'—'}}</span></div>
            </template>
            <div class="notice" v-else>{{ t('演示模式只生成模拟记录，无需计算环境。','Demo mode generates illustrative records only. No computation is started.') }}</div>
          </div>
        </section>
        <section v-else-if="step===1" class="generation-step" :class="{'method-layout':sheet}">
          <MethodMenu v-if="sheet" :selected="methodId" :supported="demo?['airss.formula']:supported" :replay="!demo"
            :warnings="demo?{}:warnings" :disabled="busy" @select="chooseMethod"/>
          <div class="stack generation-body">
            <div class="row wrap">
              <h2 data-test="method-name">{{methodName}}</h2>
              <span class="grow"/>
              <ApplyTemplate v-if="!trial && !replaying && !unresolved && (modern || demo)" :method="methodId" :profiles="profiles"
                :current="settings" :rules="rules" :extended="demo || !!rules.SYMMNO" :disabled="busy || !!seedEditor?.issues.length || unsupported || mismatch" @apply="applyTemplate"/>
            </div>
            <p class="method-description" v-if="activeMethod">{{t(...activeMethod.description)}}</p>
            <p v-else-if="unresolved" class="notice warn">{{t('无法确定原方法。请选择方法或重新登记原配置。','Select a method or restore the original registration.')}}</p>
            <p class="notice" v-if="source?.stage">{{ t('固定输入为选中的已弛豫结构','Frozen input from selected relaxed structures') }} · {{source.stage}}</p>
            <div v-else-if="modern && !catalog" class="notice">
              <span v-if="loadingCatalog">{{t('正在加载算法目录…','Loading methods…')}}</span>
              <button v-else type="button" class="link" @click="loadCatalog">{{t('重新加载算法目录','Reload methods')}}</button>
            </div>
            <template v-else-if="modern && !replaying && !unresolved">
              <p v-if="unsupported" class="notice warn">{{t('当前计算端不支持已保存的方法或参数。请升级计算端后重试。','This agent does not support the saved method or parameters. Upgrade the agent and retry.')}}</p>
              <label v-if="profiles.length || needsProfile || profile">
                {{activeMethod?.resource==='database'?t('原型数据库','Prototype database'):activeMethod?.resource==='model'?t('模型配置','Model profile'):t('已登记配置','Registered configuration')}}
                <select v-model="profile" @change="loadProfile" data-test="profile">
                  <option value="">{{needsProfile?t('请选择已登记的资源','Select a registered resource'):t('默认参数','Defaults')}}</option>
                  <option v-if="profile && !selectedProfile" :value="profile" disabled>{{profile}} · {{t('不可用','Unavailable')}}</option>
                  <option v-for="p in profiles" :key="p.name" :value="p.name" :disabled="!p.available">{{p.name}}</option>
                </select>
              </label>
              <p class="notice warn" v-if="mismatch || (needsProfile && !selectedProfile)">
                {{t('请选择或登记匹配的资源。现在可以填写参数并保存草稿。','Select or register compatible resources. You can edit parameters and save a draft now.')}}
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
              <select v-model="replay" :required="modern" @change="if(!modern) replaying=!!replay; if(replay) relax=true">
                <option value="">{{modern?t('选择来源实验','Choose an experiment'):t('不重放','No replay')}}</option>
                <option v-for="e in experiments.filter(e=>!e.task_run)" :key="e.id" :value="e.id">{{e.name}}</option>
              </select>
            </label>
            <template v-if="!unresolved">
              <TaskEditor v-if="taskProfile&&structured" v-model="tasks" :mode="mode" :trial="trial" :cell="activeMethod?.input==='cell'"/>
              <div class="notice" v-else-if="taskProfile">{{t('任务和组成由已登记的任务 YAML 提供。','Tasks and compositions come from the registered task YAML.')}}</div>
              <p v-else-if="source?.stage">{{simplePreview}} · {{source.options.num_structures}} {{t('个结构','structures')}}</p>
              <template v-else>
                <div class="row wrap input-heading">
                  <label for="formula-list">{{t('研究体系','Chemical formulas')}}</label><span class="grow"/>
                  <button type="button" class="button small" :disabled="busy || !systems.length" @click="inspectFormulas().catch(report)">{{t('检查输入','Check input')}}</button>
                  <label class="button small"><Icon name="upload" :size="15"/>{{t('导入 CSV','Import CSV')}}<input type="file" accept=".csv" hidden @change="importCSV"></label>
                </div>
                <textarea id="formula-list" v-model="formulas" rows="3" data-test="formulas" required
                  :placeholder="t('每行一个化学式，或以逗号、空格分隔','One per line, comma or space separated')"></textarea>
                <small class="input-hint">{{t('CSV 必须包含 formula 列。按计算端的标准化结果合并重复项。','CSV requires a formula column. Core normalization merges duplicates.')}}</small>
                <span v-if="duplicates && !checked.length" class="notice warn">{{ t('检测到重复项','Duplicate inputs') }} · {{duplicates}}</span>
                <div v-if="checked.length" class="table-scroll group-table">
                  <table>
                    <thead><tr><th>#</th><th>{{t('原文','Input')}}</th><th>{{demo?t('演示格式','Demo syntax'):t('归一化','Normalized')}}</th><th>{{ t('检查','Check') }}</th></tr></thead>
                    <tbody><tr v-for="(r,i) in reportRows" :key="i">
                      <td>{{i+1}}</td><td>{{r.input}}</td><td>{{r.formula||'—'}}</td>
                      <td><span :class="{'notice error':!r.formula}">{{!r.formula?t('无效','Invalid'):r.repeated?t('重复','Duplicate'):'✓'}}</span></td>
                    </tr></tbody>
                  </table>
                </div>
              </template>
              <div class="fields quantity">
                <label>{{replaying?t('每体系候选上限','Candidate limit per system'):quantityName(method, taskProfile)}}
                  <input ref="quantity" v-model.number="fields.count" :readonly="!!source?.stage || trial" required type="number" min="1" data-test="attempts">
                </label>
                <small>{{replaying?t('仅弛豫已有结构。','Relax existing structures only.'):method==='airss'
                  ?t('失败尝试计入上限。','Failed attempts count toward this limit.')
                  :t('实际可用的候选数可能少于请求数。','Fewer candidates may be available than requested.')}}</small>
              </div>
              <GeneratorParameters v-if="structured && descriptor && !unsupported" ref="generatorEditor"
                :key="editorRevision" :method="methodId" :rules="rules" :inputs="taskProfile?tasks.map(row=>row.text):systems"
                v-model="parameters"/>
              <div v-else-if="replaying || (profile && !(modern && selectedProfile?.seed))" class="notice">
                {{t('源文件保留在计算环境中，提交时校验。','Source files stay on the computing host and are checked before submission.')}}
              </div>
              <SeedEditor v-else-if="method==='airss' && !unresolved" ref="seedEditor" v-model="seed" :key="editorRevision" :draft="seedDraft" :formulas="systems" :defaults="caps.seed"
                :extended="demo || !!rules.SYMMNO"/>
              <div v-if="modern" class="method-status row wrap">
                <template v-if="blockers.length">
                  <Icon name="alert" :size="15"/>
                  <span>{{t('需处理','Needs attention')}} · {{[...new Set(blockers.map(issueLabel))].join(' · ')}}</span>
                </template>
                <span v-else-if="!checks">{{t('检查中…','Checking…')}}</span>
                <span v-else-if="slurm && (descriptor?.external || params.device==='cuda' && relax)">{{t('GPU · 计算节点待验证','GPU · Compute node unverified')}}</span>
                <span v-else-if="checks.checks.some(row=>row.required && row.state==='unknown')">{{t('当前环境待验证','Environment unverified')}}</span>
                <span v-else class="method-ready"><Icon name="check" :size="16"/>{{t('当前环境检查通过','Environment checks passed')}}</span>
                <span class="grow"/>
                <button type="button" class="link" :disabled="busy" @click="saveDraft(true)">{{t('前往配置','Configure environment')}}</button>
              </div>
            </template>
          </div>
        </section>
        <section v-else-if="step===2">
          <button v-if="waitingForCatalog && !loadingCatalog" type="button" class="link" @click="loadCatalog">{{t('重新加载算法目录','Reload methods')}}</button>
          <div class="row"><h2>{{ t('启用结构弛豫','Relax generated structures') }}</h2><span class="grow"></span>
            <ElSwitch v-model="relax" :disabled="!!replay" :aria-label="t('启用结构弛豫','Enable relaxation')"/>
          </div>
          <div v-if="relax" class="fields space">
            <label>{{ t('计算后端','Backend') }}
              <select v-model="params.backend">
                <option v-for="b in caps.backends" :key="b" :value="b">{{b}}</option>
              </select>
            </label>
            <label>{{ t('已登记模型','Registered model') }}
              <select v-model="params.model" required><option value="" disabled>{{t('请登记模型','Register a model')}}</option>
                <option v-for="m in models" :key="m" :value="m" :disabled="!!caps.model_backends?.[m] && caps.model_backends[m]!==params.backend">{{m}} {{caps.model_backends?.[m]}}</option></select>
            </label>
            <label>{{t('优化器','Optimizer')}}<select v-model="params.optimizer"><option>FIRE</option><option>BFGS</option></select></label>
            <label>{{t('计算设备','Device')}}<select v-model="params.device"><option>cpu</option><option :disabled="params.backend==='ase'">cuda</option></select></label>
            <p class="notice warn" v-if="params.backend==='ase' && params.device!=='cpu'">{{ t('ASE 需要手动选择 CPU。','Choose CPU for ASE.') }}</p>
            <p class="notice warn" v-if="missingCuda">{{ t(
              '计算环境无法加载 libcudart.so。请先为 Symmetrix 加载匹配的 CUDA 运行库并重新检查，再用一个候选验证。',
              'Cannot load libcudart.so. Load the matching CUDA runtime for Symmetrix, check again and test one candidate first.'
            ) }}</p>
            <label>{{t('最大力阈值','Force tolerance')}} (eV/Å)<input v-model.number="params.fmax" type="number" step="any" min="0" required></label>
            <label>{{t('最大迭代数','Iteration limit')}}<input v-model.number="params.max_iterations" type="number" min="1" required></label>
            <label>{{t('外部压力','Pressure')}} (GPa)<input v-model.number="params.pressure_gpa" type="number" step="any" required></label>
            <label v-if="params.backend==='torch_sim'">{{t('弛豫批大小','Relaxation batch size')}}
              <input v-model.number="params.batch_size" type="number" min="1" :max="separateRelaxation?undefined:1" required>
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
            <label>CPU {{t('总核数上限','core budget')}}<input type="number" min="1" max="65536" v-model.number="cpu" required data-test="auto-cpus">
              <small>{{t('整个实验可同时使用的逻辑核数。','Maximum logical CPUs across all workers.')}}</small>
            </label>
            <label v-if="params.device==='cuda'">GPU {{t('总卡数上限','card budget')}}<input type="number" min="1" :max="multiGpu ? cpu : 1" v-model.number="cards" required data-test="auto-gpus">
              <small v-if="multiGpu">{{t('多卡验证中，每卡一个进程，按同一型号独立排队。','Experimental multi-GPU mode queues one worker per matching card.')}}</small>
              <small v-else>{{t('当前环境使用一张可见 GPU。','This environment uses one visible GPU.')}}</small>
            </label>
            <DurationField v-model="fields.timeout" :label="t('候选超时','Candidate timeout')"/>
            <DurationField v-model="fields.total" optional :label="t('每体系累计时限','Time limit per system')"/>
          </div>
          <ResourceControls v-else v-model="fields" v-model:advanced="advanced" v-model:original="original"
            :view="view" :task="taskProfile" :slurm="slurm" :relax="relax" :simple="simple" :copied="!!source" :supports-cap="supportsCap"/>
          <template v-if="slurm">
            <h3 class="section-title">Slurm</h3>
            <div class="fields">
              <label v-for="key in schedulerKeys" :key="key">{{label(key)}}
                <input v-if="key==='cpus_per_task'" type="number" min="1" v-model.number="scheduler[key]">
                <input v-else v-model.trim="scheduler[key]" :placeholder="key==='gres'?(automatic?'gpu:5090:1':'gpu:1'):key==='time_limit'?'01:00:00':key==='memory'?'4G':''">
              </label>
            </div>
            <p v-if="automatic" class="muted space">{{t('系统根据分区的内存限制分配 CPU。内存和时限按每个数组任务申请。','CPU allocation accounts for partition memory limits. Memory and time are per array task.')}}</p>
            <p v-else class="muted space">{{t('每任务 CPU 留空时匹配线程预算。内存和作业时限按每个数组任务申请。','Blank CPU requests match the thread budget. Memory and time limits apply per array task.')}}</p>
            <button type="button" class="button small space" :disabled="busy||!caps.tools.srun" @click="checkNode">
              {{t('申请计算节点检查','Check a compute node')}}
            </button>
            <p class="muted space">{{ t('可选。使用 srun 检查工具和模型可见性，实际计算时才加载权重。','Optional srun probe of tool and model visibility. Weights load during computation.') }}</p>
            <template v-if="nodeReport">
              <p class="muted">{{t('仅探测 1 个 CPU，最多 1 分钟。此读数不限制正式作业。','This probe requests 1 CPU for up to 1 minute. It does not cap the job.')}}</p>
              <p class="space">{{nodeReport.node}} · {{nodeReport.job}} · Python {{nodeReport.python}} · Core {{nodeReport.core}}</p>
              <p>CPU {{nodeReport.cpus}} · GPU {{nodeReport.visible_gpus??t('未验证','Not verified')}}</p>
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
            v-model:original="calibratedSettings" @review="next"/>
        </section>
        <section v-else-if="plan" class="stack">
          <h2>{{ t('核对计算配置','Review configuration') }}</h2>
          <div class="notice">{{t('预检通过。尚未启动计算。','Preflight passed. No job has started.') }}</div>
          <p v-if="modern">{{methodName}} · {{slurm?'Slurm':'Linux'}}</p>
          <AutomaticSummary v-if="plan.resources.automatic" :budget="plan.resources"/>
          <ResourceSummary v-else :view="view" :estimate="estimate" :plan="plan" :fields="fields" :settings="settings" :task="taskProfile" :demo="demo"/>
          <p>{{taskProfile ? t('独立任务 ID','Task IDs') : t('标准化体系','Normalized systems')}} · {{plan.systems.join(' · ')}}</p>
          <p v-if="plan.normalized.length>plan.systems.length" class="notice warn">{{ t('已合并重复项','Merged duplicates') }} · {{plan.normalized.length-plan.systems.length}}</p>
          <div class="readout">
            <template v-if="plan.experiment_dir">
              {{t('实际保存目录','Experiment folder')}}<code>{{plan.experiment_dir}}</code>
              <small>{{t('可读写','Read & write')}} · {{bytes(destination?.free_bytes)}} {{t('可用','free')}}
                <template v-if="slurm"> · {{nodeReport?.storage?.shared?t('计算节点已验证','Compute node verified'):t('仅检查了登录节点','Login host checked only')}}</template>
              </small>
            </template>
            {{t('控制目录','Run directory')}}<code>{{plan.run_dir}}</code>{{t('结构目录','Output directory')}}<code>{{plan.output_dir}}</code>
          </div>
          <p v-if="plan.seed">{{t('第一个体系的最终种子文件','Final seed for the first system')}}</p>
          <pre v-if="plan.seed" class="code">{{plan.seed}}</pre>
          <details><summary>{{ t('完整设置及配置摘要','All settings and configuration hash') }}</summary><pre class="code">{{JSON.stringify(settings,null,2)}}{{'\n'}}{{plan.config_hash}}</pre></details>
        </section>
        <template v-if="step===2">
          <ResourceSummary v-if="!automatic" class="space" :view="view" :estimate="estimate" :fields="fields" :settings="settings" :task="taskProfile" :demo="demo"/>
          <p v-if="issue" class="notice error space" role="alert">{{issue}}</p>
        </template>
        <footer class="form-actions" :class="{'generation-actions':step===1}">
          <template v-if="step===1">
            <small class="method-totals">
              {{num(systemCount)}} {{taskProfile?t('个任务',systemCount===1?'task':'tasks'):t('个体系',systemCount===1?'system':'systems')}}
              <template v-if="fields.count && !replaying"> · {{quantityTotal(method)}} {{num(systemCount * fields.count)}}</template>
            </small>
            <span class="grow"/>
            <button v-if="modern && !trial" type="button" class="button" :disabled="busy || unresolved" @click="saveDraft()">{{t('保存草稿','Save draft')}}</button>
            <button type="button" class="button" :disabled="busy || unresolved || unsupported || mismatch || (replaying && !replay)" @click="openSave">
              <Icon name="save" :size="16"/>{{t('保存为模板','Save template')}}
            </button>
          </template>
          <button type="button" class="button" :disabled="busy" @click="step ? back(step-1) : go('overview')">{{step?t('上一步','Back'):t('取消','Cancel')}}</button>
          <span v-if="step!==1" class="grow"></span>
          <button class="button primary" type="submit" :disabled="busy || waitingForCatalog || (step===1 && unresolved) || (step===2 && (!!issue || loadingNode || (automatic && pending)))" data-test="next">
            {{busy?t('处理中…','Working…'):step===3?(demo?t('启动演示','Start demo'):t('确认并提交','Confirm and submit')):step===2?t('检查参数','Validate'):t('下一步','Next')}}<Icon name="right" :size="16"/>
          </button>
        </footer>
      </form>
      <aside v-if="step!==1" class="card padded summary">
        <h3>{{ t('实验摘要','Experiment summary') }}</h3>
        <dl>
          <dt>{{label('environments')}}</dt><dd>{{demo?t('演示环境','Demo mode'):host?.name}} {{slurm?'· Slurm':''}}</dd>
          <dt>{{t('生成方法','Generation method')}}</dt><dd>{{methodName}}</dd>
          <dt>{{t('弛豫','Relaxation')}}</dt><dd>{{relax?(params.backend==='symmetrix'?'Symmetrix':params.backend):'—'}}</dd>
          <dt>{{taskProfile ? t('独立任务','Tasks') : t('研究体系','Systems')}}</dt><dd>{{view.tasks ?? t('待检查','Pending')}}</dd>
          <dt>{{quantityTotal(method,replaying)}}</dt><dd>{{view.attempts == null ? t('待检查','Pending') : num(view.attempts)}}</dd>
          <template v-if="step>=2">
            <dt>{{t('并发上限','Peak tasks')}}</dt><dd>{{automatic ? plan?.resources.concurrent ?? t('待核对','Pending') : view.concurrent ?? '—'}}</dd>
            <dt>{{slurm && !automatic ? t('CPU 申请','CPU request') : t('CPU 预算','CPU budget')}}</dt><dd>{{automatic ? cpu : view.demand ?? '—'}}</dd>
          </template>
        </dl>
        <p class="muted">{{simplePreview}}</p>
        <template v-if="modern && !unresolved">
          <div v-if="blockers.length" class="notice warn">{{t('需处理','Needs attention')}} · {{blockers.map(issueLabel).join(' · ')}}</div>
          <button class="button space" :disabled="busy" @click="saveDraft(true)">{{t('前往配置','Configure environment')}}</button>
          <button v-if="!trial" class="button space" :disabled="busy" @click="saveDraft()">{{t('保存草稿','Save draft')}}</button>
        </template>
        <button class="button space" :disabled="busy || unresolved || unsupported || mismatch || !!seedDraft || (step===2 && !!issue)" @click="openSave"><Icon name="save"/>{{ t('保存为模板','Save template') }}</button>
      </aside>
    </div>
    <ElDialog v-model="saving" :title="t('保存参数模板','Save template')" width="min(440px,94vw)" append-to-body>
      <label>{{t('模板名称','Template name')}}<input v-model="templateName" maxlength="120"></label>
      <button class="button primary space" :disabled="!templateName.trim()" @click="save">{{t('保存','Save')}}</button>
    </ElDialog>
  </template>
</template>

<style scoped>
.allocation-modes { display: flex; gap: 2px; background: var(--segment); padding: 3px; border-radius: 9px }
.allocation-modes button { border: 1px solid transparent; background: transparent; color: var(--muted); padding: 6px 12px; border-radius: 7px; font-size: 13px }
.allocation-modes button[aria-pressed=true] { background: var(--raised); color: var(--ink); border-color:var(--edge); box-shadow:0 1px 2px #0000000a }
</style>
