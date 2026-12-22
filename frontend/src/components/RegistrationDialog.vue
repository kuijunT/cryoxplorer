<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { ElDialog } from 'element-plus'
import { api } from '../api'
import type { ModelCheck, ProjectReport, ResourceEntry, Registrations } from '../api/types'
import { t } from '../locales'
import { generatorModes, generatorNames, modeName } from '../stores/setup'
import { generatorPaths, installationDefaults, installedModels, profileName, projectModels, tcspFiles,
  uniqueEnvironment, type InstallationPaths, type InstallContext, type InstallPurpose } from './installation'
import { registrationGuides, type FieldIssue } from './setupGuides'
import { registrationIssue } from './setupIssues'
import SetupField from './SetupField.vue'
import ModelChecklist from './ModelChecklist.vue'
import ProjectChecks from './ProjectChecks.vue'
import InstallAssistant from './InstallAssistant.vue'

const props = defineProps<{
  environment: string; initialModel?: string; kind: string; mode: string; saved: Registrations
  installation?: InstallationPaths; machine?: string; directory?: string
}>()
const emit = defineEmits<{ close: []; saved: [entry: ResourceEntry] }>()
const model = props.kind === 'model'
const modes: Record<string, string[]> = { ...generatorModes, model: ['symmetrix', 'ase', 'torch_sim'] }
const paths: InstallationPaths = props.installation ?? installationDefaults
const available = modes[props.kind].filter(mode => installedModels(paths, props.kind, mode).length)
const supportsRoot = (kind: string) => props.saved.shared_profiles && ['mattergen','crystalflow'].includes(kind)
const initialMode = supportsRoot(props.kind) ? 'shared' : available.length && !available.includes(props.mode) ? available[0]
  : modes[props.kind].includes(props.mode) ? props.mode : modes[props.kind][0]
const preferred = installedModels(paths, props.kind, initialMode).find(id => id === props.initialModel)
const checkpoint = ref<string>()
const form = reactive<ResourceEntry>({
  name: '', kind: props.kind, mode: initialMode,
  paths: props.installation ? generatorPaths(props.installation, props.kind, initialMode, preferred) : {},
})
const shared = computed(() => form.mode === 'shared')
const project = computed(() => shared.value && props.saved.generator_project_discovery)
const report = ref<ProjectReport>()
const advanced = ref<HTMLDetailsElement>()
const assistant = ref<InstallContext>()
const duplicate = ref(false)
const overrides = ['model_root', 'environment_file'] as const
const interpreters = computed(() => [...new Set([...(report.value?.interpreters ?? []), ...props.saved.interpreters])])
const existing = computed(() => props.saved.entries.filter(r => r.kind === form.kind && (shared.value || r.mode !== 'shared')))
const choices = computed(() => installedModels(paths, form.kind, form.mode))
const guides = computed(() => registrationGuides(form.kind, form.mode, form.paths, paths, checkpoint.value, project.value))
const inputs = computed(() => project.value ? ['environment', 'source_root'] : model ? ['model'] : Object.keys(generatorPaths(installationDefaults, form.kind, form.mode)))
const preview = ref<{ preview: string; entry: ResourceEntry; models?: ModelCheck[] }>()
const canSave = computed(() => !shared.value || preview.value?.models?.some(row => row.status === 'ready'))
const checklist = ref<HTMLDivElement>()
const issue = ref<FieldIssue>()
const busy = ref(false)
const submit = ref<HTMLButtonElement>()
const url = '/environments/' + props.environment + '/registrations'
let suggestion = ''
function initializeProject() {
  if (!project.value) return
  const automatic = !form.name || form.name === suggestion
  suggestion = profileName(generatorNames[form.kind], props.saved.entries.map(item => item.name))
  if (automatic) form.name = suggestion
  if (form.paths.source_root) {
    // Wizard defaults must not mask a custom inventory or an existing installation.
    delete form.paths.environment_file
    if (form.paths.model_root === projectModels(form.paths.source_root, form.kind)) delete form.paths.model_root
  } else {
    const entries = existing.value.map(item => item.paths)
    const environment = uniqueEnvironment(form.kind, props.saved.interpreters, entries.map(p => p.environment))
    if (environment) form.paths.environment = environment
    const sources = [...new Set(entries.map(p => p.source_root).filter(Boolean))]
    if (sources.length === 1) form.paths.source_root = sources[0]
  }
}
initializeProject()
onMounted(() => { if (project.value && props.installation) void check(true) })
watch(() => form.kind, kind => {
  form.mode = supportsRoot(kind) ? 'shared' : kind === props.kind ? initialMode : modes[kind][0]
  form.paths = kind === props.kind && props.installation ? generatorPaths(props.installation, kind, form.mode) : {}
  if (!project.value && form.name === suggestion) form.name = ''
  initializeProject()
})
watch(choices, names => {
  const entered = form.paths.model_dir?.split('/').pop()
  checkpoint.value = names.find(name => name === entered) ?? names.find(name => name === preferred) ?? names[0]
}, { immediate: true, flush: 'sync' })
watch(checkpoint, (name, previous) => {
  if (!name || !props.installation || form.kind !== props.kind) return
  const path = form.paths.model_dir
  if (path && path.split('/').pop() === previous && path.startsWith((paths.model_roots?.[form.kind] ?? paths.weights).replace(/\/+$/, '') + '/'))
    form.paths.model_dir = generatorPaths(paths, form.kind, form.mode, name).model_dir
})
watch(() => form.paths.model_dir, path => {
  const match = choices.value.find(name => path?.endsWith('/' + name))
  if (match) checkpoint.value = match
})
watch(form, () => {
  preview.value = undefined
  report.value = undefined
  duplicate.value = false
  issue.value = undefined
}, { flush: 'sync' })
function resetOverrides() {
  for (const key of overrides) delete form.paths[key]
  if (form.paths.source_root) void check(true)
}
function repair(purpose: InstallPurpose, models?: string[]) {
  assistant.value = {
    purpose, models, modelDirs: report.value?.model_dirs,
    paths: { ...form.paths, environment: form.paths.environment || report.value?.paths.environment || '' },
  }
}
function backFromAssistant(kind: string, values: InstallationPaths, purpose: InstallPurpose) {
  const updated = generatorPaths(values, kind, 'shared')
  if (purpose === 'install' || purpose === 'source' || purpose === 'weights') form.paths.source_root = updated.source_root
  if (purpose !== 'weights' && purpose !== 'source') form.paths.environment = updated.environment
  if (purpose === 'weights' || purpose === 'install') {
    if (updated.model_root !== projectModels(updated.source_root, kind) || form.paths.model_root)
      form.paths.model_root = updated.model_root
  }
  assistant.value = undefined
  void check(true)
}
async function check(rescan = false) {
  if (busy.value) return
  const required = project.value ? ['source_root'] : inputs.value
  const empty = !form.name ? 'name' : required.find(key => !form.paths[key])
  if (empty) {
    issue.value = { key: empty, message: t('请填写', 'Enter the ') + guides.value[empty].label }
    return
  }
  busy.value = true
  issue.value = undefined
  let entry: ResourceEntry = { ...form, paths: Object.fromEntries(Object.entries(form.paths).filter(([, v]) => v)) }
  try {
    if (preview.value && !rescan && canSave.value) {
      if (project.value) entry = preview.value.entry
      await api(url, { entry, confirmed: true, preview: preview.value.preview })
      emit('saved', entry)
    } else {
      preview.value = undefined
      duplicate.value = false
      if (project.value) {
        report.value = undefined
        const result = await api<ProjectReport>(url + '/discover', { kind: form.kind, ...entry.paths })
        if (!form.paths.environment && result.paths.environment) form.paths.environment = result.paths.environment
        report.value = result
        if (advanced.value && overrides.some(k => ['missing','invalid'].includes(result.checks[k].state))) advanced.value.open = true
        if (Object.values(result.checks).every(row => row.state === 'ready')) {
          entry = { ...entry, paths: result.paths, model_dirs: result.model_dirs }
          preview.value = await api(url + '/preview', { entry })
        }
      } else preview.value = await api(url + '/preview', { entry })
    }
  } catch (e) {
    if (project.value && /shared paths are already configured/.test(String(e))) duplicate.value = true
    else {
      issue.value = registrationIssue(e instanceof Error ? e.message : String(e), entry)
      if (issue.value.key && !guides.value[issue.value.key]) issue.value.key = undefined
    }
    preview.value = undefined
  }
  finally { busy.value = false }
  await nextTick()
  if (!issue.value?.key) (checklist.value ?? submit.value)?.scrollIntoView({ block: project.value && report.value ? 'start' : 'nearest' })
}
function reuse(key: string) {
  const item = existing.value.find(e => e.name === key)
  if (!item) return
  if (shared.value && item.mode !== 'shared') {
    const { model_dir, ...common } = item.paths
    form.paths = { ...common, model_root: model_dir.replace(/\/[^/]+\/?$/, '') }
  } else { form.mode = item.mode; form.paths = { ...item.paths } }
}
</script>
<template>
  <ElDialog :model-value="true" top="5vh" :title="model?t('配置弛豫模型','Configure relaxation model'):t('配置结构生成器','Configure structure generator')"
    width="min(700px,94vw)" @close="emit('close')" append-to-body>
    <form novalidate @submit.prevent="check()" class="stack setup-dialog">
      <div v-if="project" class="notice">
        {{installation?t('已带入安装路径。请核对识别结果，再保存配置。','Setup paths filled in. Review the results before saving.'):
          t('在计算端选择已安装的环境和项目。检查只读取文件，不下载模型，也不申请 GPU。','Choose the installed environment and project on the host. This check only reads files, with no downloads or GPU requests.')}}
      </div>
      <div v-else class="notice">
        {{model?t('请选择计算端已有的可信模型文件。','Use a trusted model file on the computing host.'):
          installation && form.kind===kind?t('已填入安装助手中的路径，请核对。','Review the paths filled in from the installation assistant.'):
          t('填写已安装的生成器在计算端的路径。这里只保存配置，不会安装软件。','Enter paths for an installed generator on the computing host. Saving a configuration does not install software.')}}
        {{t('示例仅供参考。请按计算端实际位置填写可信的 Linux 绝对路径或以 ~/ 开头的路径。','Replace examples with trusted absolute Linux paths or paths starting with ~/ on the host.')}}
      </div>
      <fieldset class="stack" :disabled="busy">
        <div class="fields">
          <label v-if="!model">{{t('结构生成器','Structure generator')}}<select v-model="form.kind">
            <option v-for="(_,k) in generatorModes" :key="k" :value="k">{{generatorNames[k]}}</option>
          </select><small>{{t('选择已在计算端安装的软件。','Select the software installed on your host.')}}</small></label>
          <label v-if="!shared">{{model?t('弛豫后端','Relaxation backend'):t('生成模式','Generation mode')}}<select v-model="form.mode">
            <option v-for="m in (form.kind===kind && available.length ? available : modes[form.kind])" :key="m" :value="m">{{model?generatorNames[m]:modeName(form.kind,m)}}</option>
          </select><small>{{model?t('选择将使用这个模型的软件。','Choose the software that will use this model.'):
            form.kind==='tcsp'?t('用已有晶体结构替换元素。','Substitute elements in existing structures.'):
            t('当前计算端只支持单个模型。升级 Core 后可共用配置。','This agent supports one model per profile. Upgrade Core to share a profile.')}}</small></label>
          <label v-if="choices.length>1">{{t('官方模型','Official model')}}
            <select data-test="registration-model" v-model="checkpoint">
              <option v-for="name in choices" :key="name" :value="name">{{name}}</option>
            </select>
            <small>{{t('选择用于路径提示的模型。实际模型由权重目录确定。','The model guides the path example. The checkpoint folder determines the model.')}}</small>
          </label>
          <SetupField name="name" v-model="form.name" :guide="guides.name" :issue="issue" :wide="!model && !shared && !existing.length"
            maxlength="100" data-test="registration-name"/>
          <label v-if="existing.length && !project" :class="{ 'full-field': shared }">{{t('复制已有配置（可选）','Copy an existing configuration (optional)')}}
            <select :key="form.kind" @change="reuse(($event.target as HTMLSelectElement).value)">
              <option value="" disabled selected>{{t('选择要复制的配置','Choose a configuration')}}</option>
              <option v-for="item in existing" :key="item.name" :value="item.name">{{item.name}} · {{model?generatorNames[item.mode]:modeName(item.kind,item.mode)}}</option>
            </select>
            <small>{{t('复制路径后请核对，原配置保持不变。','Review the copied paths. The original stays unchanged.')}}</small>
          </label>
        </div>
        <SetupField v-for="k in inputs" :key="form.kind+k" :name="k" v-model="form.paths[k]" :guide="guides[k]" :issue="issue"
          :data-test="'resource-'+k" :list="k==='environment'?'interpreters':undefined"/>
        <datalist id="interpreters"><option v-for="item in interpreters" :key="item" :value="item"/></datalist>
        <div v-if="project" class="row wrap project-actions">
          <button type="button" class="link" @click="repair('install')">{{t('查看安装教程','Installation guide')}} ↗</button>
        </div>
        <details v-if="form.kind==='tcsp'" class="setup-overrides">
          <summary>{{t('自定义文件路径（通常可以跳过）','Custom paths (usually optional)')}}</summary>
          <div class="stack">
            <small>{{t('使用标准目录时，以下五项全部留空即可。只填写存放位置不同的项目。','Leave all five blank for the standard layout. Only fill in items stored elsewhere.')}}</small>
            <SetupField v-for="(_, k) in tcspFiles" :key="k" :name="k" v-model="form.paths[k]" :guide="guides[k]" :issue="issue"
              :data-test="'resource-'+k"/>
          </div>
        </details>
      </fieldset>
      <div v-if="project && report" ref="checklist" class="stack project-results">
        <ProjectChecks :report="report" :busy="busy" @repair="repair"/>
        <ModelChecklist :models="report.models" :busy="busy" :kind="form.kind" @refresh="check(true)" @repair="repair('weights',$event)"/>
        <p v-if="duplicate" class="notice">{{t('这套路径已有配置，已完成重新检查。可直接在实验中使用。','These paths already have a profile. Checks are complete. You can use it in your experiment.')}}</p>
      </div>
      <div v-else-if="preview?.models" ref="checklist">
        <ModelChecklist :models="preview.models" :busy="busy" @refresh="check(true)"/>
      </div>
      <div v-else-if="preview" class="notice setup-review">
        <b>{{t('路径检查通过，请核对后保存。已有配置不会被覆盖。','Paths checked. Review before saving. Existing configurations are preserved.')}}</b>
        <dl><template v-for="(value,key) in preview.entry.paths" :key="key"><dt>{{guides[key].label}}</dt><dd>{{value}}</dd></template></dl>
        <details><summary>{{t('查看完整配置','View full configuration')}}</summary><pre class="code">{{JSON.stringify(preview.entry,null,2)}}</pre></details>
      </div>
      <details v-if="project" ref="advanced" class="setup-overrides" data-test="project-advanced">
        <summary>{{t('高级配置（通常无需修改）','Advanced settings (optional)')}}</summary>
        <fieldset :disabled="busy" class="stack">
          <label v-if="existing.length">{{t('复制已有配置的路径','Copy paths from a profile')}}
            <select :key="form.kind" @change="reuse(($event.target as HTMLSelectElement).value)">
              <option value="" disabled selected>{{t('选择配置','Choose a profile')}}</option>
              <option v-for="item in existing" :key="item.name" :value="item.name">{{item.name}}</option>
            </select>
          </label>
          <div v-for="key in overrides" :key="key">
            <SetupField :name="key" :data-test="'resource-'+key" :issue="issue" :guide="guides[key]"
              :model-value="form.paths[key] || (report?.checks[key].state==='ready' ? report.paths[key] : '')"
              @update:model-value="form.paths[key]=$event || ''"/>
            <small v-if="!form.paths[key] && report?.checks[key].state==='ready'" class="detected">{{t('✓ 自动识别','✓ Detected')}}</small>
            <small v-else-if="report?.checks[key].state==='missing' || report?.checks[key].state==='invalid'" class="field-problem">
              {{key==='model_root'?t('请核对模型目录，或用安装助手补充模型。','Check the model root or use the assistant to add weights.'):t('请核对 JSON 文件，或点击上方「生成环境清单」。','Check the JSON file or use Create inventory above.')}}
            </small>
          </div>
          <details v-if="report && Object.keys(report.model_dirs).length" class="field-details">
            <summary>{{t('查看每个模型的实际目录','Resolved model folders')}}</summary>
            <div class="field-checklist"><code v-for="(dir,id) in report.model_dirs" :key="id">{{dir}}</code></div>
          </details>
          <button type="button" class="link" @click="resetOverrides">{{t('恢复自动识别','Restore automatic detection')}}</button>
        </fieldset>
      </details>
      <div class="notice error" v-if="issue && !issue.key" role="alert">{{issue.message}}</div>
      <div class="row wrap" :class="{ 'project-footer': project }">
        <template v-if="project"><span class="grow"/><button type="button" class="button" @click="emit('close')">{{duplicate?t('完成','Done'):t('取消','Cancel')}}</button></template>
        <button v-if="!duplicate" class="button primary" ref="submit" :disabled="busy || (!!preview && !canSave)" data-test="registration-action">
          {{busy && shared?t('正在核对文件…','Checking files…'):preview?t('保存配置','Save configuration'):project?report?t('重新检查','Check again'):t('检查安装情况','Check installation'):shared?t('识别并校验模型','Find and verify models'):t('检查并预览','Check and preview')}}
        </button>
      </div>
    </form>
  </ElDialog>
  <InstallAssistant v-if="assistant" :machine="machine || 'Linux'" :feature="form.kind" :directory="directory"
    :environment="environment" :context="assistant" :paths="interpreters" :return-to-form="true"
    @close="assistant=undefined" @configure="backFromAssistant" @recheck="assistant=undefined; check(true)"/>
</template>

<style scoped>
.project-results { scroll-margin-top: 12px }
.project-actions, .project-footer { width: 100% }
.project-footer { border-top: 1px solid var(--rule); padding-top: 14px }
.detected { color: var(--green) }
.setup-overrides fieldset { margin-top: 14px }
</style>
