<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { ElDialog } from 'element-plus'
import { api } from '../api'
import { t } from '../locales'
import { checkLabel, generatorModes, generatorNames } from '../stores/setup'
import type { Check, ProjectReport, ResourceEntry } from '../api/types'
import { installationDefaults, projectModels, officialModels, packageDefaults,
  type InstallationPaths, type InstallStep, type InstallContext, type InstallPurpose } from './installation'
import { installationGuides, type FieldIssue } from './setupGuides'
import { installationIssue } from './setupIssues'
import SetupField from './SetupField.vue'
import InstallationWalkthrough from './InstallationWalkthrough.vue'
import Icon from './Icon.vue'
import OfficialResources from './OfficialResources.vue'
import ModelDownloads from './ModelDownloads.vue'
import ModelChecklist from './ModelChecklist.vue'

const props = defineProps<{
  machine: string; initialModel?: string; feature?: string; paths?: string[]; checks?: Check[]; directory?: string
  context?: InstallContext; environment?: string; returnToForm?: boolean; profiles?: ResourceEntry[]
}>()
const emit = defineEmits<{ close: []; recheck: [directory: string]; configure: [kind: string, paths: InstallationPaths, purpose: InstallPurpose] }>()
const external = ['mattergen', 'crystalflow'] as const
const calculators = ['ase', 'symmetrix', 'torch_sim']
const kind = external.find(key => key === props.feature)
const preset = props.context
const existingProfiles = props.profiles?.filter(item => item.kind === kind && item.mode === 'shared') ?? []
const installed = existingProfiles.length === 1 ? existingProfiles[0] : undefined
const requested = preset?.models ?? (props.initialModel && kind === 'mattergen' ? [props.initialModel] : [])
const all = (key: string) => Object.values(officialModels[key]).flat()
const initial = (key: string) => kind === key && requested.length ? [...requested] : all(key)
const custom = reactive({ mattergen: kind === 'mattergen' && !!requested.length, crystalflow: kind === 'crystalflow' && !!requested.length })
const projects: Record<string,string> = {}
if (kind) projects[kind] = preset?.paths.source_root || installationDefaults.sources + '/' + kind
const form = reactive({
  purpose: (preset?.purpose || 'install') as InstallPurpose, projects, verify_only: false, mattergen_download: 'lfs' as 'lfs'|'direct',
  model_roots: Object.fromEntries(external.map(k => [k, k === kind && preset?.paths.model_root ||
    projectModels(projects[k] || installationDefaults.sources + '/' + k, k)])),
  ...installationDefaults, mattergen_models: initial('mattergen'), crystalflow_models: initial('crystalflow'),
  reuse: [] as string[], ap_wheel: '', calculators: {} as Record<string, string>,
  features: [props.feature || 'core'], offline: false, existing: !!props.directory,
  ...packageDefaults, core: props.directory || packageDefaults.core,
})
if (kind && preset?.paths.environment) form[kind] = preset.paths.environment
if (kind && ['inventory','adapter'].includes(form.purpose)) form.reuse.push(kind)
const full = computed(() => form.purpose === 'install')
const weights = computed(() => full.value || form.purpose === 'weights')
const needsAdapter = computed(() => needsExternal.value && (full.value || form.purpose === 'adapter'))
const scan = ref<ProjectReport>()
const scanning = ref(false)
const scanWarning = ref('')
const projectPath = (key: string) => form.projects[key] ?? (form.sources && form.sources.replace(/\/+$/, '') + '/' + key)
const savedTarget = computed(() => !!kind && !props.returnToForm && !!preset &&
  preset.paths.source_root === projectPath(kind) && preset.paths.model_root === form.model_roots[kind])
for (const k of external) {
  let previous = projectPath(k)
  watch(() => projectPath(k), project => {
    if (!project) return
    if (form.model_roots[k] === projectModels(previous, k)) form.model_roots[k] = projectModels(project, k)
    previous = project
  })
}
const selectedModels: Record<string, string[]> = {}
function scope(key: typeof external[number], value: 'all'|'custom'|'verify') {
  const field = key === 'mattergen' ? 'mattergen_models' : 'crystalflow_models'
  if (custom[key]) selectedModels[key] = [...form[field]]
  custom[key] = value === 'custom'
  form.verify_only = value === 'verify'
  form[field] = custom[key] ? selectedModels[key] ?? [] : all(key)
}
function choose(purpose: 'install'|'weights') {
  const target = single.value
  if (!target || purpose === form.purpose) return
  form.purpose = purpose
  if (!kind) {
    if (purpose === 'weights') form.projects[target] = projectPath(target)
    else delete form.projects[target]
  }
  if (purpose === 'weights') {
    if (installed && !preset?.paths.source_root && form.projects[target] === installationDefaults.sources + '/' + target)
      form.projects[target] = installed.paths.source_root
    if (props.environment) void nextTick(checkFiles)
  }
}
const steps = ref<InstallStep[]>([])
const issue = ref<FieldIssue>()
const options = ref<HTMLElement>()
const busy = ref(false)
const start = ref<HTMLElement>()
const selected = (key: string) => form.features.includes(key)
const generators = computed(() => external.filter(selected))
const single = computed(() => form.features.length === 1 ? generators.value[0] : undefined)
const projectField = computed(() => kind || (form.purpose === 'weights' && single.value))
watch(single, (current, previous) => {
  if (previous && current !== previous) {
    form.purpose = 'install'
    form.verify_only = false
    delete form.projects[previous]
  }
})
const backends = computed(() => calculators.filter(selected))
const guides = computed(() => installationGuides(form, generators.value, backends.value))
const projectGuide = computed(() => ({
  label: generatorNames[single.value!] + t(' 项目目录', ' project folder'),
  tag: (form.offline || form.purpose === 'weights') ? 'prepare' as const : 'create' as const,
  hint: form.offline || form.purpose === 'weights'
    ? t('选择计算端已有的项目根目录，保留其中的 .git 文件夹。','Choose the existing project on the host, including its hidden .git folder.')
    : t('命令会将项目克隆到这里。普通源码 ZIP 缺少 .git 信息，请用下方生成的命令。','The clone command uses this folder. Source ZIPs omit .git. Use the command below.'),
  example: installationDefaults.sources + '/' + single.value,
}))
const needsExternal = computed(() => generators.value.length > 0)
const needsCalculator = computed(() => backends.value.length > 0)
const needsCore = computed(() => ['core','tcsp','pyxtal','airss',...calculators].some(selected))
const installsCore = computed(() => needsCore.value && (!form.existing || ['core','tcsp','pyxtal'].some(selected)))
const gaps = computed(() => [...new Set(props.checks?.filter(c => selected(c.component) && c.key !== 'profile'
  && ['missing', 'unregistered'].includes(c.state)).map(checkLabel))])
const core = computed(() => needsCore.value ? form.core : (props.directory || packageDefaults.core))
const connected = computed(() => !!props.feature && (!needsCore.value || core.value === props.directory))
let sequence = 0
let scanId = 0
watch(form, () => { sequence++; steps.value = []; issue.value = undefined }, { flush: 'sync' })
watch(() => single.value && [form.projects[single.value], form.model_roots[single.value], form.purpose], () => {
  scanId++
  scan.value = undefined
  scanWarning.value = ''
  scanning.value = false
}, { flush: 'sync' })
async function checkFiles() {
  const kind = single.value
  if (!kind || !props.environment || !form.projects[kind]) return
  const id = ++scanId
  scanning.value = true
  scanWarning.value = ''
  try {
    const source_root = form.projects[kind]
    const root = form.model_roots[kind]
    const result = await api<ProjectReport>('/environments/' + props.environment + '/registrations/discover', {
      kind, source_root, environment: preset?.paths.environment || undefined,
      model_root: root && root !== projectModels(source_root, kind) ? root : undefined,
    })
    if (id === scanId) scan.value = result
  } catch (e) {
    if (id !== scanId) return
    scan.value = undefined
    scanWarning.value = t('未能读取项目。请核对目录，也可以生成仅检查命令。', 'Cannot read this project. Check the path or generate a verification-only command.') + ' ' + String(e)
  } finally { if (id === scanId) scanning.value = false }
}
onMounted(() => {
  if (form.purpose === 'inventory' && preset?.paths.environment) void plan()
  if (form.purpose === 'weights' && props.environment) void checkFiles()
})
async function display(items: InstallStep[]) {
  steps.value = items
  await nextTick()
  start.value?.focus({ preventScroll: true })
  start.value?.closest('.el-dialog')?.scrollIntoView({ block: 'start' })
}
async function plan() {
  const id = ++sequence
  busy.value = true
  issue.value = undefined
  try {
    const sameProject = kind && preset?.paths.source_root === form.projects[kind]
    const match = kind && installed?.paths.source_root === form.projects[kind]
    const model_dirs = scan.value?.model_dirs ?? (sameProject ? preset?.modelDirs : match ? installed?.model_dirs : undefined)
    const result = await api<{ guide: InstallStep[] }>('/installation/plan', { ...form, core: core.value, model_dirs })
    if (id === sequence) await display(result.guide)
  } catch (e) {
    if (id !== sequence) return
    // Only visible inputs can explain a rejected path. Ignore hidden defaults and blank optional wheels.
    const paths: Record<string, string> = {}
    options.value?.querySelectorAll<HTMLInputElement>('.setup-field input').forEach(input => {
      if (input.required || input.value.trim()) paths[input.name] = input.value.trim()
    })
    issue.value = installationIssue(String(e), paths, core.value)
  }
  finally { busy.value = false }
}
function configure(kind: string) {
  const { sources, weights, mattergen, crystalflow } = form
  const paths: InstallationPaths = {
    sources, weights, mattergen, crystalflow, projects: { ...form.projects },
    model_roots: { ...form.model_roots }, mattergen_models: [...form.mattergen_models],
  }
  if (props.environment && form.purpose === 'weights' && (kind === 'mattergen' || kind === 'crystalflow')) {
    // Supplementing weights never creates the default Python environment.
    paths[kind] = preset?.paths.environment || scan.value?.paths.environment || ''
  }
  emit('configure', kind, paths, form.purpose)
}
</script>

<template>
  <ElDialog :model-value="true" top="5vh" @close="emit('close')" :title="kind ? t('安装助手 · ','Installation assistant · ')+generatorNames[kind] : t('安装助手','Installation assistant')" width="min(810px,94vw)" append-to-body>
    <div class="stack setup-dialog" ref="options">
      <div class="notice install-heading" ref="start" tabindex="-1"><Icon name="environments"/> {{machine==='Linux'?t('本机','Local'):machine}} · Linux / Bash · {{t('仅生成命令，不会自动执行','Copy only. No automatic execution.')}}</div>
      <InstallationWalkthrough v-if="steps.length" :steps="steps" :features="form.features" :offline="form.offline" :existing="form.existing"
        :reuse="form.reuse" :paths="form"  :connected="connected" :core="core" :purpose="form.purpose" :verify-only="form.verify_only"
        :return-to-form="returnToForm" :already-saved="savedTarget" @edit="display([])"
        @recheck="emit('recheck',needsCore ? form.core : directory || '')" @configure="configure"/>
      <template v-else>
        <template v-if="!kind">
          <div class="row wrap"><b>{{t('选择要安装或检查的组件','Choose what to install or check')}}</b><span class="grow"/>
            <button class="link" @click="form.features=Object.keys(generatorNames)">{{t('全选','Select all')}}</button>
          </div>
          <div class="feature-list">
            <label class="inline" v-for="(title,key) in generatorNames" :key="key"><input type="checkbox" v-model="form.features" :value="key">{{title}}</label>
          </div>
        </template>
        <template v-if="single">
          <div v-if="weights" class="install-choice">
            <button type="button" :aria-pressed="full" data-test="install-new" @click="choose('install')">
              <b>{{t('全新安装','New installation')}}</b>
              <small>{{t('下载项目、安装环境和依赖，准备模型。','Get the project, environment, dependencies and models.')}}</small>
            </button>
            <button type="button" :aria-pressed="!full" data-test="install-supplement" @click="choose('weights')">
              <b>{{t('补充已有模型','Add missing models')}}</b>
              <small>{{t('检查已有文件，只获取缺失的权重。','Check installed files and get missing weights only.')}}</small>
            </button>
          </div>
          <b v-else>{{form.purpose==='inventory'?t('生成环境清单','Create inventory'):form.purpose==='source'?t('获取兼容的项目版本','Get a compatible checkout'):t('安装生成器连接组件','Install the generator connector')}}</b>
          <OfficialResources :kind="single"/>
        </template>
        <p v-if="full && gaps.length" class="notice warn">{{t('当前检查发现缺项','Missing items')}} · {{gaps.join(' · ')}}</p>
        <div class="install-prep" v-if="full || form.purpose==='adapter'">
          <b>{{t('开始前请准备好','Before you start')}}</b>
          <ol>
            <li>{{t('在 Linux 上打开终端。使用远程机器时，请先通过 SSH 登录上方机器。下方路径都指向这台机器，~/ 表示你的主目录。','Open a Linux terminal. For a remote machine, sign in to the host above over SSH first. All paths refer to that host. ~/ means your home directory.')}}</li>
            <li v-if="installsCore || needsAdapter">{{t('把发行包 Linux-Core 中所需的 .whl 文件上传到 ~/cryox。安装前请用发行包内的 SHA256SUMS 核对文件。','Upload the required .whl files from Linux-Core to ~/cryox. Check them against the release SHA256SUMS before installation.')}}</li>
            <li v-if="full && form.features.some(k=>generatorModes[k])">{{t('安装后，在「配置结构生成器」里保存路径。已有完整安装时，可直接关闭助手并配置。','After installation, save the paths in Configure structure generator. Already installed? Close this guide and go straight to configuration.')}}</li>
            <li v-if="selected('gpu') || selected('slurm')">{{t('Slurm 和 GPU 由站点提供，助手只生成检查命令。','Your site provides Slurm and GPUs. The guide only checks their availability.')}}</li>
          </ol>
          <details v-if="installsCore || needsAdapter">
            <summary>{{t('第一次使用？查看文件准备和登录方法','First time? See file transfer and sign-in instructions')}}</summary>
            <ol>
              <li>{{t('向维护者获取与当前工作台配套的计算端发行文件。独立生成器需要以 cryoxplorer_generators- 开头的安装包，主环境安装包以 cryoxplorer- 开头。无需解压 .whl 文件。','Obtain the matching computing release from the maintainer. Use cryoxplorer_generators- for independent generators and cryoxplorer- for Core. Leave the .whl files intact.')}}</li>
              <li>{{t('本机可在文件管理器打开主目录，新建 cryox 文件夹并复制文件。远程机器请用 SFTP 工具登录同一账号，在远端主目录新建 cryox 文件夹，把文件拖进去。','Locally, open your home folder, create cryox and copy the files. For a remote host, sign in with the same account in an SFTP client, create cryox in the remote home directory and drag the files there.')}}</li>
              <li>{{t('远程登录时，打开终端或 Windows PowerShell，输入 ssh 用户名@服务器地址，替换为管理员提供的账号和地址。登录成功后，再粘贴本向导的命令。','For SSH, open a terminal or Windows PowerShell. Enter ssh user@host with your account and server address. Sign in before pasting the commands from this guide.')}}</li>
              <li>{{t('确认下面的文件名与上传的一致。若文件放在其他目录，填写它在 Linux 上的实际路径。','Check that each file name below matches the uploaded file. For custom locations, enter the actual Linux paths.')}}</li>
            </ol>
          </details>
        </div>
        <div class="fields" v-if="needsCore || (needsExternal && form.purpose!=='inventory')">
          <label :class="{'full-field': needsExternal && !form.offline}">{{t('安装包来源','Package source')}}<select v-model="form.offline">
            <option :value="false">{{t('联网安装','Online')}}</option><option :value="true">{{t('离线安装','Offline')}}</option>
          </select><small>{{form.offline?t('计算端无法联网时，须先上传所需文件。','Transfer files to the host before installing offline.'):
            t('请确认计算端能访问软件仓库。','Check that the host can reach the software repositories.')}}</small></label>
          <SetupField v-if="form.offline && full" name="wheelhouse" v-model="form.wheelhouse" :guide="guides.wheelhouse" :issue="issue"/>
          <SetupField v-if="!projectField && (needsExternal || selected('tcsp'))" name="sources" v-model="form.sources" :guide="guides.sources" :issue="issue"/>
          <SetupField v-if="projectField && form.purpose!=='adapter'" wide name="project" v-model="form.projects[projectField]" :guide="projectGuide" :issue="issue"/>
          <SetupField v-if="needsCalculator" name="weights" v-model="form.weights" :guide="guides.weights" :issue="issue"/>
          <SetupField v-if="needsAdapter" wide name="adapter" v-model="form.adapter" :guide="guides.adapter" :issue="issue"/>
        </div>
        <section v-if="needsCore" class="install-options">
          <h3>{{t('CryoXplorer 主环境','CryoXplorer Core environment')}}</h3>
          <div class="fields">
            <label>{{t('主环境安装方式','Core setup')}}<select v-model="form.existing">
              <option :value="false">{{t('新建主环境','Create a Core environment')}}</option><option :value="true">{{t('使用已有主环境（venv 或 Conda）','Use an existing venv or Conda environment')}}</option>
            </select><small>{{t('首次安装可新建，已有专用环境时可复用。','Create one for the first install or reuse a dedicated environment.')}}</small></label>
            <SetupField name="core" v-model="form.core" :guide="guides.core" :issue="issue" list="known-envs"/>
            <SetupField v-if="installsCore" wide name="package" v-model="form.package" :guide="guides.package" :issue="issue"/>
            <SetupField v-if="selected('airss') || needsCalculator" name="ap_wheel" v-model="form.ap_wheel" :guide="guides.ap_wheel" :issue="issue"/>
            <SetupField v-for="key in backends" :key="key" :name="key" v-model="form.calculators[key]" :guide="guides[key]" :issue="issue"/>
          </div>
        </section>
        <section v-if="needsExternal && (full || form.purpose==='adapter' || form.purpose==='inventory')" class="install-options">
          <h3>{{t('生成器独立环境','Separate generator environments')}}</h3>
          <div v-for="key in generators" :key="key" class="fields">
            <SetupField :name="key" v-model="form[key]" :guide="guides[key]" :issue="issue" list="known-envs"/>
            <label v-if="full" class="inline"><input type="checkbox" :value="key" v-model="form.reuse">{{t('在已有环境中安装 ','Install into an existing environment · ')}}{{generatorNames[key]}}</label>
          </div>
          <p v-if="full || form.purpose==='adapter'" class="muted">{{t('为每个生成器选择与主环境分开的目录。勾选已有环境后，命令会向该环境安装依赖。','Use separate directories for Core and each generator. Reusing an environment installs dependencies into it.')}}</p>
        </section>
        <template v-if="weights">
          <ModelDownloads v-for="key in generators" :key="key" :kind="key" :offline="form.offline"
            :repair="!full" :dedicated="!!single" :root="form.model_roots[key]" :verify="form.verify_only" :custom="custom[key]"
            v-model:chosen="form[key==='mattergen'?'mattergen_models':'crystalflow_models']" v-model:method="form.mattergen_download" @scope="scope(key,$event)">
            <details class="field-details" :open="!kind || !!context?.models?.length && !full">
              <summary>{{t('查看目录要求或自定义位置','Folder requirements and custom location')}}</summary>
              <SetupField :name="key+'_root'" v-model="form.model_roots[key]" :guide="guides[key+'_root']" :issue="issue"
                :open-details="!!context?.models?.length && !full"/>
              <p v-if="context?.models?.length" class="muted">{{t('校验失败时保留原文件。请换用新的空目录并返回配置页检查。缺少配套文件时请对照上方清单补齐。',
                'Keep invalid files intact. Use a new empty destination and check the profile again. Use the checklist above to identify missing files.')}}</p>
            </details>
          </ModelDownloads>
          <template v-if="single && !full && environment">
            <button type="button" class="button small" data-test="check-existing" :disabled="scanning || !form.projects[single]" @click="checkFiles">
              {{scanning?t('正在检查…','Checking…'):t('检查已有模型','Check installed models')}}
            </button>
            <p v-if="scanWarning" role="alert" class="notice warn">{{scanWarning}}</p>
            <ModelChecklist v-if="scan" :models="scan.models" :kind="single" read-only/>
          </template>
        </template>
        <datalist id="known-envs"><option v-for="path in paths" :key="path" :value="path"/></datalist>
        <p v-if="needsCore" class="notice warn">{{t('请勿修改正在运行实验的主环境。建议先在新目录验证安装。','Keep Core environments used by active jobs unchanged. Test the installation in a new directory first.')}}</p>
        <button class="button primary" data-test="install-plan"
          :disabled="busy || scanning || !form.features.length || weights && generators.some(k=>!form[k==='mattergen'?'mattergen_models':'crystalflow_models'].length)" @click="plan">
          {{full?t('生成分步安装指南','Generate step-by-step guide'):form.purpose==='weights'&&form.verify_only?t('生成检查命令','Generate verification command'):t('生成操作步骤','Generate instructions')}}<Icon name="right"/>
        </button>
        <div v-if="issue && !issue.key" class="notice error" role="alert">{{issue.message}}</div>
      </template>
    </div>
  </ElDialog>
</template>

<style scoped>
.install-choice { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,245px),1fr)); gap: 10px }
.install-choice button { display: flex; flex-direction: column; align-items: start; text-align: left; gap: 5px; padding: 13px 15px; border: 1px solid var(--edge); border-radius: 10px; white-space: normal }
.install-choice button[aria-pressed=true] { background: var(--soft); border-color: var(--accent); color: var(--accent) }
.install-choice small { line-height: 1.5 }
.field-details .setup-field { margin-top: 10px }
</style>
