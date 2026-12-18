<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api, newId } from '../api'
import type { Catalog, Check, CheckReport, Registrations, ResourceEntry, Settings, Target } from '../api/types'
import { t, time } from '../locales'
import { capabilities, environment, experiments, host, report } from '../stores/workspace'
import { methodKey, methodTitle, controls, parameterDefaults } from './methods'
import { blocked, checkLabel, generatorNames, modeName, openForm, returnToSetup, stateText } from '../stores/setup'
import type { SavedForm } from '../stores/setup'
import InstallAssistant from './InstallAssistant.vue'
import RegistrationDialog from './RegistrationDialog.vue'
import Icon from './Icon.vue'

const emit = defineEmits<{ select: [directory: string] }>()
const id = environment.value
const url = '/environments/' + id
const caps = capabilities.value!
const core = host.value?.directory || caps.directory
const defaults = host.value?.defaults
const requested = returnToSetup.value?.environment === id ? returnToSetup.value.target : undefined
returnToSetup.value = undefined
const tab = ref(requested ? 'task' : 'overview')
const category = ref('generators')
const expanded = ref(requested?.generator || '')
const target = reactive<Target>({
  generator: 'airss', mode: 'formula', operation: 'generate', backend: 'symmetrix', device: 'cpu',
  slurm: !!caps.slurm_only || defaults?.execution === 'slurm', gres: String(defaults?.slurm.gres || ''),
  model: Object.keys(caps.models)[0] || '', profile: '', ...requested,
})
const allocation = reactive({ partition: String(defaults?.slurm.partition || ''), account: String(defaults?.slurm.account || '') })
const catalog = shallowRef<Catalog>()
const saved = shallowRef<Registrations>({ entries: [], interpreters: [] })
const draft = shallowRef<SavedForm>()
const result = shallowRef<CheckReport>()
const node = shallowRef<{ node: string; job: string; checks: Check[]; visible_gpus: number | null }>()
const installer = ref('')
const register = ref('')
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
  { id: 'generators', name: t('生成器', 'Generators'), icon: 'viewer', items: ['airss', 'pyxtal', 'tcsp', 'mattergen', 'crystalflow'].filter(k => catalog.value?.generators[k]) },
  { id: 'relaxation', name: t('结构弛豫', 'Relaxation'), icon: 'experiments', items: caps.backends },
  { id: 'slurm', name: 'Slurm', icon: 'environments', items: ['slurm'] },
  { id: 'gpu', name: t('GPU 与运行库', 'GPU & runtime'), icon: 'desktop', items: ['gpu'] },
])
const active = computed(() => categories.value.find(c => c.id === category.value)!)
const items = computed(() => result.value?.checks || [])
const required = computed(() => items.value.filter(row => row.required).sort((a, b) => Number(blocked(b)) - Number(blocked(a))))
const issues = computed(() => required.value.filter(blocked))
const profiles = computed(() => catalog.value?.profiles.filter(p => p.generator === target.generator && p.mode === target.mode) || [])
const modes = computed(() => catalog.value?.generators[target.generator]?.modes || [])
const usesProfile = computed(() => !['airss', 'pyxtal'].includes(target.generator) || profiles.value.length > 0)
const gpu = computed(() => target.operation !== 'replay' && catalog.value?.generators[target.generator]?.external || target.operation !== 'generate' && target.device === 'cuda')
const selectedRun = ref('')
const sources = computed(() => experiments.value.filter(e => !e.task_run && e.state?.tasks.length))
const status = computed(() => Object.fromEntries(categories.value.flatMap(g => g.items.map(k => [k, summary(k)]))))
function rows(name: string) { return items.value.filter(r => r.component === name) }
function summary(name: string) {
  const all = rows(name)
  const missing = all.find(blocked)
  if (missing) return { state: 'blocked', text: checkLabel(missing) + ' · ' + checkState(missing) }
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
function chooseProfile() {
  target.profile = profiles.value.find(p => p.available)?.name || ''
}
function chooseGenerator() {
  target.mode = modes.value[0] || 'formula'
  chooseProfile()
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
function actionText(row: Check) {
  if (selection(row)) return t('选择已有配置', 'Select existing')
  if (row.action === 'probe') return t('检查节点', 'Check node')
  if (row.action === 'register') return t('登记资源', 'Register')
  if (row.action === 'configure') return t('修改配置', 'Configure')
  if (row.action === 'diagnose') return t('深入检查', 'Inspect')
  return t('安装指引', 'Installation')
}
function resolve(row: Check) {
  const select = selection(row)
  if (select) select.focus()
  else if (row.action === 'register') register.value = row.group === 'relaxation' ? 'model' : row.component
  else if (row.action === 'probe') { tab.value = 'task'; void probe() }
  else if (row.action === 'configure') tab.value = 'task'
  else if (row.action === 'diagnose') {
    if (row.group === 'generators') {
      target.generator = row.component
      target.profile = row.profile
      target.mode = catalog.value?.profiles.find(p => p.name === row.profile)?.mode || 'formula'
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
watch([target, tab], () => {
  sequence++; node.value = undefined; result.value = undefined; busy.value = false
  clearTimeout(timer)
  if (catalog.value) timer = setTimeout(() => inspect(), 180)
}, { flush: 'sync', deep: true })
watch(allocation, () => { node.value = undefined })
let loadVersion = 0
async function load(entry?: ResourceEntry) {
  const version = ++loadVersion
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
      target.generator = entry.kind
      target.mode = entry.mode
      target.profile = entry.name
      category.value = 'generators'
      expanded.value = entry.kind
    }
    await inspect()
  } catch (e) { if (!closed && version === loadVersion) error.value = String(e) }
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
  register.value = ''
  try {
    const fresh = await api<typeof caps>('/capabilities?environment=' + id)
    if (closed || id !== environment.value) return
    capabilities.value = fresh
    ElMessage.success(t('登记已保存', 'Registration saved'))
    await load(entry)
  } catch (e) { report(e) }
}
function resume() {
  if (!draft.value || id !== environment.value) return
  const form: SavedForm = JSON.parse(JSON.stringify(draft.value))
  if (form.target.generator === target.generator && form.target.mode === target.mode && target.profile && form.settings.generation && target.profile !== form.settings.profile &&
    confirm(t('草稿使用当前选中的资源配置？', 'Use the selected registration for the draft?') + ' ' + target.profile)) {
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
  if (probing.value || !target.slurm || !capabilities.value?.tools.srun) return
  const slurm = Object.fromEntries(Object.entries({ ...allocation, gres: target.gres }).filter(([, v]) => v))
  if (!confirm(t('申请计算节点检查，1 个 CPU，最长 1 分钟。', 'Allocate 1 CPU for up to 1 minute on a compute node?') + '\n' + JSON.stringify(slurm))) return
  const key = JSON.stringify([target, allocation])
  probing.value = true
  try {
    const result = await api<NonNullable<typeof node.value>>(url + '/probe', { confirmed: true, target, slurm })
    if (!closed && key === JSON.stringify([target, allocation])) node.value = result
  } catch (e) { report(e) }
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
    ...(target.slurm ? { slurm: { ...defaults?.slurm, ...allocation, gres: target.gres } } : {})
  }
  if (target.operation === 'replay') {
    const run = sources.value.find(r => r.id === selectedRun.value)
    if (!run) return
    settings.replay = run.id; settings.formulas = [run.systems[0]]
  } else if (generator === 'airss') {
    if (profile?.seed) settings.profile = profile.name
    settings.formulas = ['Si']; settings.seed = profile?.seed || '#NFORM=1\n#SYMMOPS=1\n#VARVOL=20\n#MINSEP=1.5\n'
  } else {
    const parameters = { ...parameterDefaults(controls(info, mode)), ...profile?.parameters }
    if (mode !== 'chemical_system') delete parameters.diffusion_guidance_factor
    settings.generation = { name: generator, mode, parameters }
    if (target.profile) settings.profile = target.profile
    if (info.external || profile?.kind === 'task') settings.generation.tasks = profile?.tasks?.length ? profile.tasks.slice(0, 1) : [
      { task_id: 'trial', generation_mode: mode, conditions: mode === 'formula' ? { formula: 'Na4Cl4' } : mode === 'chemical_system' ? { elements: ['Li', 'O'] } : {} },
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
      <label v-if="target.operation!=='replay' && modes.length>1">{{t('生成模式','Mode')}}<select v-model="target.mode" @change="chooseProfile">
        <option v-for="mode in modes" :key="mode" :value="mode">{{modeName(mode)}}</option></select></label>
      <label v-if="target.operation!=='replay' && usesProfile">{{t('资源配置','Profile')}}<select ref="profileSelect" v-model="target.profile">
        <option value="">{{t('未选择','None selected')}}</option>
        <option v-for="p in profiles" :key="p.name" :value="p.name" :disabled="!p.available">{{p.name}}</option></select></label>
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
      <label v-if="target.slurm&&gpu">GRES<input v-model.trim="target.gres" placeholder="gpu:1"></label>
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
          <button v-if="['generators','relaxation'].includes(category)" class="button small" @click="register=category==='relaxation'?'model':['tcsp','mattergen','crystalflow'].includes(target.generator)?target.generator:'tcsp'">
            <Icon name="plus"/>{{t('登记资源','Register resources')}}</button>
        </div>
        <div v-for="name in active.items" :key="name" class="setup-component">
          <button class="setup-summary" :aria-expanded="expanded===name" @click="expanded=expanded===name?'':name">
            <Icon :name="expanded===name?'down':'arrow'"/><b>{{generatorNames[name]}}</b>
            <span class="muted">{{environmentLabel(name)}}</span>
            <span class="setup-state" :class="status[name]?.state">{{status[name]?.text}}</span>
            <span class="link">{{t('详情','Details')}}</span>
          </button>
          <div v-if="expanded===name" class="checks-table">
            <div class="row wrap" v-if="['tcsp','mattergen','crystalflow'].includes(name)">
              <button class="link" @click="register=name">{{t('配置已有资源','Register resources')}}</button>
              <button class="link" @click="installer=name">{{t('安装指引','Installation')}}</button>
            </div>
            <div v-for="(r,i) in rows(name)" :key="i" class="check-row">
              <span><b>{{checkLabel(r)}}</b><small v-if="r.profile">{{r.profile}} · {{r.environment==='core'?t('主环境','Core'):t('独立环境','Independent')}}</small></span>
              <code>{{r.value||'—'}}<small v-if="r.expected">{{t('要求','Expected')}} {{r.expected}}</small></code>
              <span class="setup-state" :class="blocked(r)?'blocked':r.state">{{checkState(r)}}</span>
              <button class="link" v-if="r.state!=='ready'" @click="resolve(r)">{{actionText(r)}}</button>
            </div>
          </div>
        </div>
      </section>
    </template>
    <section v-else class="card padded">
      <div class="row wrap">
        <h2 v-if="result">{{issues.length?t('阻止提交的缺项','Blocking checks')+' · '+issues.length:t('未发现阻止项','No known blockers')}}</h2>
        <span class="grow"/><button class="button" :disabled="busy" @click="inspect(true)">{{t('深入检查','Deep check')}}</button>
      </div>
      <p class="muted space">{{result?.deep?t('深入检查完成。已核对所选任务的依赖和资源。','Deep check complete for the selected task.'):t('仅列出目标任务需要的组件。深入检查读取文件并核对依赖，可能耗时。两种检查都不会提交作业。','Only task requirements are listed. Deep checks read files and verify dependencies. Neither check submits a job.')}}</p>
      <div class="check-row" v-for="(row,i) in required" :key="i">
        <span><b>{{checkLabel(row)}}</b><small>{{row.profile||generatorNames[row.component]}}</small></span>
        <code>{{row.value||'—'}}<small v-if="row.expected">{{t('要求','Expected')}} {{row.expected}}</small></code>
        <span class="setup-state" :class="blocked(row)?'blocked':row.state">{{checkState(row)}}</span>
        <button class="link" v-if="row.state!=='ready'" @click="resolve(row)">{{actionText(row)}}</button>
      </div>
      <div class="row wrap space" v-if="target.slurm">
        <label>{{t('分区','Partition')}}<input v-model.trim="allocation.partition"></label>
        <label>{{t('账户','Account')}}<input v-model.trim="allocation.account"></label>
        <button class="button" :disabled="probing||!capabilities?.tools.srun" @click="probe">{{t('申请计算节点检查','Check compute node')}}</button>
      </div>
      <div class="notice wrap space" v-if="node">{{node.node}} · {{node.job}} · GPU {{node.visible_gpus??'—'}}
        <span v-for="(r,i) in node.checks.filter(r=>r.state!=='ready')" :key="i">{{checkLabel(r)}} · {{checkState(r)}}</span>
      </div>
      <div v-if="target.operation!=='replay'&&usesProfile" class="row wrap space">
        <button v-if="!['airss','pyxtal'].includes(target.generator)" class="link" @click="register=target.generator">{{t('登记已有资源','Register existing resources')}}</button>
        <button class="link" @click="installer=target.generator">{{t('查看安装步骤','View installation steps')}}</button>
      </div>
      <div class="row wrap section-title">
        <label v-if="target.operation==='replay'">{{t('候选来源','Candidate source')}}<select v-model="selectedRun"><option value="">—</option><option v-for="r in sources" :key="r.id" :value="r.id">{{r.name}}</option></select></label>
        <button class="button primary" :disabled="!catalog||!result||busy||!!issues.length||(target.operation==='replay'&&!selectedRun)" @click="trial">{{t('预填单样本试算','Prepare one sample')}}</button>
        <small>{{t('打开独立实验，确认前不会启动计算。','Opens a separate experiment. Nothing runs until confirmed.')}}</small>
      </div>
    </section>
  </div>
  <InstallAssistant v-if="installer" :machine="host?.host||host?.name||'Linux'" :feature="installer" :directory="core" :paths="saved.interpreters" :checks="items" @close="installer=''" @recheck="recheck"/>
  <RegistrationDialog v-if="register" :kind="register" :saved="saved" :environment="id" :mode="register==='model'?target.backend:target.mode" @saved="registered" @close="register=''"/>
</template>
