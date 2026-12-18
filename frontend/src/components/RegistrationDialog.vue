<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElDialog } from 'element-plus'
import { api } from '../api'
import type { ResourceEntry, Registrations } from '../api/types'
import { t } from '../locales'
import { generatorNames, modeName } from '../stores/setup'

const props = defineProps<{ environment: string; kind: string; mode: string; saved: Registrations }>()
const emit = defineEmits<{ close: []; saved: [entry: ResourceEntry] }>()
const modes: Record<string, string[]> = { model: ['symmetrix', 'ase', 'torch_sim'], tcsp: ['formula'], mattergen: ['chemical_system', 'unconditional'], crystalflow: ['formula', 'unconditional'] }
const initial = modes[props.kind] ? props.kind : 'model'
const form = reactive<ResourceEntry>({ name: '', kind: initial, mode: modes[initial].includes(props.mode) ? props.mode : modes[initial][0], paths: {} })
const external = computed(() => ['mattergen', 'crystalflow'].includes(form.kind))
const fields = computed<Record<string, string>>(() => ({
  model: t('模型文件', 'Model file'), resource_root: t('TCSP 根目录', 'TCSP root'), environment: t('独立 Python 环境目录', 'Independent Python environment'),
  source_root: t('上游源码目录', 'Upstream source root'), model_dir: t('模型目录', 'Model directory'), environment_file: t('环境清单 JSON', 'Inventory JSON'),
}))
const overrides = ['database', 'template_dir', 'embeddings', 'model_dir', 'tokenizer_dir']
const preview = ref<{ preview: string; checked: string[]; entry: ResourceEntry }>()
const error = ref('')
const busy = ref(false)
const url = '/environments/' + props.environment + '/registrations'
watch(() => form.kind, kind => { form.mode = modes[kind][0]; form.paths = {} })
watch(form, () => { preview.value = undefined; error.value = '' })
async function check() {
  busy.value = true
  error.value = ''
  const entry = { ...form, paths: Object.fromEntries(Object.entries(form.paths).filter(([, v]) => v)) }
  try {
    if (preview.value) {
      await api(url, { entry, confirmed: true, preview: preview.value.preview })
      emit('saved', entry)
    } else preview.value = await api(url + '/preview', { entry })
  } catch (e) { error.value = String(e); preview.value = undefined }
  finally { busy.value = false }
}
function reuse(key: string) {
  const item = props.saved.entries.find(e => e.name === key)
  if (item) { form.mode = item.mode; form.paths = { ...item.paths } }
}
</script>
<template>
  <ElDialog :model-value="true" :title="t('登记计算资源','Register resources')" width="min(700px,94vw)" @close="emit('close')" append-to-body>
    <form @submit.prevent="check" class="stack setup-dialog">
      <div class="notice">{{t('只登记受信任的 Linux 资源。请使用绝对路径或 ~/ 开头的路径。不会修改已有配置。','Register trusted Linux resources only. Use absolute paths or ~/. Existing profiles are preserved.')}}</div>
      <fieldset class="stack" :disabled="busy">
        <div class="fields">
          <label>{{t('资源类型','Resource type')}}<select v-model="form.kind">
            <option v-for="(_,k) in modes" :key="k" :value="k">{{generatorNames[k]||t('弛豫模型','Relaxation model')}}</option>
          </select></label>
          <label>{{t('适用模式','Mode')}}<select v-model="form.mode">
            <option v-for="m in modes[form.kind]" :key="m" :value="m">{{generatorNames[m]||modeName(m)}}</option>
          </select></label>
          <label>{{t('登记名称','Registration name')}}<input required maxlength="100" v-model.trim="form.name" placeholder="e.g. MACE-01" data-test="registration-name">
            <small>{{t('使用英文字母、数字、点、横线与下划线','Use letters, digits, dots, hyphens and underscores')}}</small></label>
          <label>{{t('复用已登记路径','Reuse registered paths')}}<select @change="reuse(($event.target as HTMLSelectElement).value)">
            <option value="">—</option><option v-for="item in saved.entries.filter(r=>r.kind===form.kind)" :key="item.name">{{item.name}}</option>
          </select></label>
        </div>
        <label v-for="k in external?['environment','source_root','model_dir','environment_file']:form.kind==='model'?['model']:['resource_root']" :key="k">{{fields[k]}}
          <input v-model.trim="form.paths[k]" required :data-test="'resource-'+k" :list="k==='environment'?'interpreters':undefined" placeholder="~/…">
        </label>
        <datalist id="interpreters"><option v-for="item in saved.interpreters" :key="item" :value="item"/></datalist>
        <details v-if="form.kind==='tcsp'"><summary>{{t('自定义资源路径（可选）','Override resource paths (optional)')}}</summary>
          <label v-for="k in overrides" :key="k">{{k}}<input v-model.trim="form.paths[k]"></label>
        </details>
      </fieldset>
      <div v-if="preview" class="notice wrap"><b>{{t('以下路径检查通过，请核对登记内容','Paths checked. Review before saving')}}</b>
        {{preview.checked.join(' · ')}}<pre class="code">{{JSON.stringify(preview.entry,null,2)}}</pre></div>
      <div class="notice error" v-if="error" role="alert">{{error}}</div>
      <button class="button primary" :disabled="busy" data-test="registration-action">{{preview?t('确认保存登记','Confirm registration'):t('检查并预览','Check and preview')}}</button>
    </form>
  </ElDialog>
</template>
