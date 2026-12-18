<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElDialog, ElMessage } from 'element-plus'
import { api } from '../api'
import { t } from '../locales'
import { checkLabel, generatorNames } from '../stores/setup'
import type { Check } from '../api/types'
import Icon from './Icon.vue'

const props = defineProps<{ machine: string; feature?: string; paths?: string[]; checks?: Check[]; directory?: string }>()
const emit = defineEmits<{ close: []; recheck: [directory: string] }>()
const external = ['mattergen', 'crystalflow']
const form = reactive({
  reuse: [] as string[], ap_wheel: '', calculators: {} as Record<string, string>,
  features: [props.feature || 'core'], offline: false, existing: !!props.directory,
  core: props.directory || '~/cryox-envs/workbench', package: '~/cryox/cryoxplorer-0.2.0+workbench.4-py3-none-any.whl',
  wheelhouse: '~/cryox/wheels', sources: '~/packages', weights: '~/models',
  adapter: '~/cryox/cryoxplorer_generators-0.1.0+workbench.2-py3-none-any.whl',
  mattergen: '~/cryox-envs/mattergen', crystalflow: '~/cryox-envs/crystalflow',
})
const steps = ref<{ key: string; command: string }[]>([])
const problem = ref('')
const busy = ref(false)
const needsExternal = computed(() => external.some(k => form.features.includes(k)))
const gaps = computed(() => [...new Set(props.checks?.filter(c => form.features.includes(c.component) && ['missing', 'unregistered'].includes(c.state)).map(checkLabel))])
let sequence = 0
watch(form, () => { sequence++; steps.value = []; problem.value = '' })
async function plan() {
  const id = ++sequence
  busy.value = true
  problem.value = ''
  try {
    const result = await api<{ steps: typeof steps.value }>('/installation/plan', form)
    if (id === sequence) steps.value = result.steps
  } catch (e) { problem.value = String(e) }
  finally { busy.value = false }
}
async function copy(text: string) {
  try { await navigator.clipboard.writeText(text); ElMessage.success(t('命令已复制', 'Copied commands')) }
  catch { problem.value = t('请选中命令手动复制', 'Select the commands and copy manually') }
}
function note(key: string) {
  switch (key) {
    case 'core': return t('使用 Python 3.12+。从维护者获取匹配的 Core wheel 或源码目录，先核对发行包 SHA256SUMS。', 'Use Python 3.12+. Obtain the matching Core wheel or source tree from the maintainer. Verify SHA256SUMS first.')
    case 'airss': return t('向站点获取兼容的 AIRSSpy 和 AIRSS buildcell。此处检查 AP 接口，普通上游版本可能不兼容。', 'Ask for the site-compatible AIRSSpy and AIRSS buildcell. This checks AP commands. Stock versions may differ.')
    case 'tcsp': return t('准备 TCSP 数据库、模板、embedding 和 BERTOS 资源。检查后在工作台登记资源根目录。', 'Prepare the database, templates, embedding and BERTOS files, then register the TCSP root.')
    case 'gpu': case 'slurm': return t('系统级组件由站点提供。请向管理员确认驱动、CUDA 模块、分区和权限。', 'Ask your administrator for drivers, CUDA modules, partitions and permissions.')
    case 'crystalflow': return t('示例面向 Linux x86_64、Python 3.11 和 CUDA 12.1。使用 uv 和 Git。保存 inventory.json 后登记独立环境。', 'For Linux x86_64, Python 3.11 and CUDA 12.1. Use uv and Git. Register the environment with inventory.json.')
    case 'mattergen': return t('独立环境需 uv、Git、对应 Python 和匹配的 CUDA 依赖。核对源码提交。inventory.json 仅新建，不覆盖。', 'Use uv, Git, the corresponding Python and matching CUDA dependencies. Verify the source revision. inventory.json is created without overwriting.')
    case 'mattergen_weights': return t('核对两个官方模型的 SHA-256，分别登记权重目录下的 mattergen_base 和 chemical_system。', 'Verify both SHA-256 digests. Register mattergen_base and chemical_system separately from the weights directory.')
    case 'crystalflow_weights': return t('从 CrystalFlow v1.0.0-alpha.1 发布页获取 ckpt-v1.0.0.zip，核对摘要，分别登记 CSP-mp-20 和 DNG-mp-20。', 'Get ckpt-v1.0.0.zip from the CrystalFlow v1.0.0-alpha.1 release, verify the digest and register CSP-mp-20 and DNG-mp-20 separately.')
    default: return t('向维护者索取匹配的弛豫包和可信 MACE 权重。下方用于检查安装与路径。', 'Ask the maintainer for compatible calculator packages and trusted MACE weights. These commands check packages and paths.')
  }
}
</script>

<template>
  <ElDialog :model-value="true" @close="emit('close')" :title="t('安装助手','Installation assistant')" width="min(810px,94vw)" append-to-body>
    <div class="stack setup-dialog">
      <div class="notice"><Icon name="environments"/> {{machine}} · Linux / Bash · {{t('仅生成命令，不会自动执行','Copy only. No automatic execution.')}}</div>
      <div class="row wrap"><b>{{t('选择需要的功能','Choose features')}}</b><span class="grow"/>
        <button class="link" @click="form.features=Object.keys(generatorNames)">{{t('完整安装清单','All features')}}</button>
      </div>
      <div class="feature-list">
        <label class="inline" v-for="(title,key) in generatorNames" :key="key"><input type="checkbox" v-model="form.features" :value="key">{{title}}</label>
      </div>
      <p v-if="gaps.length" class="notice warn">{{t('待配置','Review')}} · {{gaps.join(' · ')}}</p>
      <div class="fields">
        <label>{{t('主环境安装方式','Core setup')}}<select v-model="form.existing">
          <option :value="false">{{t('新建隔离环境','Create isolated environments')}}</option><option :value="true">{{t('接入已有 venv 或 Conda','Use existing venv or Conda')}}</option>
        </select></label>
        <label>{{t('软件来源','Source')}}<select v-model="form.offline">
          <option :value="false">{{t('联网安装','Online')}}</option><option :value="true">{{t('离线安装','Offline')}}</option>
        </select></label>
        <label>{{t('主环境目录','Core directory')}}<input v-model="form.core" list="known-envs"></label>
        <label>{{t('Core wheel 或源码目录','Core wheel or source directory')}}<input v-model="form.package"></label>
        <label v-if="form.offline">wheelhouse<input v-model="form.wheelhouse"></label>
        <label>{{t('源码父目录','Source parent directory')}}<input v-model="form.sources"></label>
        <label>{{t('权重目录','Weights directory')}}<input v-model="form.weights"></label>
        <label v-if="form.features.some(k=>['airss','ase','symmetrix','torch_sim'].includes(k))">{{t('兼容的 AIRSSpy wheel（已安装可留空）','Compatible AIRSSpy wheel (optional)')}}<input v-model="form.ap_wheel"></label>
        <label v-for="key in form.features.filter(k=>['ase','symmetrix','torch_sim'].includes(k))" :key="key">{{generatorNames[key]}} · {{t('站点 wheel（可选）','Site wheel (optional)')}}<input v-model="form.calculators[key]"></label>
        <label v-if="needsExternal">{{t('适配器 wheel','Adapter wheel')}}<input v-model="form.adapter"></label>
        <label v-if="form.features.includes('mattergen')">MatterGen · Python 3.10<input v-model="form.mattergen" list="known-envs"></label>
        <label v-if="form.features.includes('crystalflow')">CrystalFlow · Python 3.11<input v-model="form.crystalflow" list="known-envs"></label>
        <label class="inline" v-for="k in external.filter(k=>form.features.includes(k))" :key="k"><input type="checkbox" :value="k" v-model="form.reuse">{{generatorNames[k]}} · {{t('使用已有环境','Use existing environment')}}</label>
        <datalist id="known-envs"><option v-for="path in paths" :key="path" :value="path"/></datalist>
      </div>
      <p v-if="needsExternal" class="muted">{{t('独立环境默认用 uv 新建。已有 venv 或 Conda 时勾选复用，输入含 bin/python 的目录。权重、源码和清单路径需要在计算端可见。','New generator environments use uv. For an existing venv or Conda environment, select reuse and enter the folder containing bin/python. The compute node needs access to the weights, source and inventory.')}}</p>
      <p v-if="form.offline" class="notice">{{t('先在匹配的 Linux 和 Python 上准备全部 wheel、源码、模型及校验清单，再复制到目标机器。','Stage all wheels, sources, models and checksums on matching Linux/Python, then transfer to the target host.')}}</p>
      <p class="notice warn">{{t('安装组合需在目标机器验证。不要修改有运行中作业的环境。按顺序逐段执行，报错后先排查。','Validate recipes on the target host. Keep environments used by active jobs unchanged. Run one step at a time and stop on errors.')}}</p>
      <button class="button primary" data-test="install-plan" :disabled="busy||!form.features.length" @click="plan">{{t('生成安装步骤','Generate instructions')}}</button>
      <div v-if="problem" class="notice error" role="alert">{{problem}}</div>
      <section v-for="(step,i) in steps" :key="step.key">
        <div class="row"><b>{{i+1}} · {{generatorNames[step.key] || step.key}}</b><span class="grow"/>
          <button class="link" @click="copy(step.command)"><Icon name="copy"/>{{t('复制','Copy')}}</button></div>
        <p>{{note(step.key)}}</p><pre class="code">{{step.command}}</pre>
      </section>
      <button v-if="steps.length" class="button" @click="emit('recheck',form.core)"><Icon name="refresh"/>{{t('已执行，重新检查','Recheck after running')}}</button>
    </div>
  </ElDialog>
</template>
