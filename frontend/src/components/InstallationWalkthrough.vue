<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { t } from '../locales'
import { generatorModes, generatorNames } from '../stores/setup'
import { generatorPaths, type InstallationPaths, type InstallStep, type InstallPurpose } from './installation'
import { instruction } from './installGuide'
import Icon from './Icon.vue'
import OfficialResources from './OfficialResources.vue'

const props = defineProps<{
  steps: InstallStep[]; features: string[]; offline: boolean; existing: boolean; reuse: string[]
  paths: InstallationPaths; connected: boolean; core: string
  purpose: InstallPurpose; verifyOnly: boolean; returnToForm?: boolean; alreadySaved?: boolean
}>()
const emit = defineEmits<{ edit: []; recheck: []; configure: [kind: string] }>()
const index = ref(0)
const confirmed = ref(new Set<number>())
const heading = ref<HTMLElement>()
const generators = computed(() => props.features.filter(k => generatorModes[k]))
const pages = computed(() => props.steps.map(step => {
  const kind = step.feature.replace(/_weights$/, '')
  const reuse = kind === 'core' ? props.existing : props.reuse.includes(kind)
  const guide = instruction(step, props.offline, reuse, props.verifyOnly)
  return { ...step, ...guide, kind, name: generatorNames[kind] || 'Linux' }
}))
const page = computed(() => pages.value[index.value])
const firstWeights = computed(() => pages.value.findIndex(item => item.feature.endsWith('_weights')))
const copyError = ref(false)
async function copy() {
  try {
    await navigator.clipboard.writeText(page.value.command)
    ElMessage.success(t('已复制，请在计算端终端粘贴并执行。', 'Copied. Paste and run this in the terminal on the computing host.'))
  } catch { copyError.value = true }
}
async function visit(next: number) {
  copyError.value = false
  index.value = next
  await nextTick()
  heading.value?.focus({ preventScroll: true })
  heading.value?.closest('.el-dialog')?.scrollIntoView({ block: 'start' })
}
function confirmStep() {
  confirmed.value.add(index.value)
  const next = index.value + 1
  if (next === pages.value.length && confirmed.value.size < next) {
    void visit(pages.value.findIndex((_, i) => !confirmed.value.has(i)))
  } else void visit(next)
}
</script>
<template>
  <section class="stack install-guide">
    <div class="row wrap">
      <button class="link" @click="emit('edit')"><Icon name="back"/>{{t('修改安装选项','Edit installation options')}}</button>
      <span class="grow"/>
      <label class="step-picker">
        <select :aria-label="t('查看安装步骤','Browse steps')" :value="index" @change="visit(Number(($event.target as HTMLSelectElement).value))">
          <option v-for="(item,i) in pages" :key="i" :value="i">{{confirmed.has(i)?'✓ ':''}}{{i+1}} · {{item.name}} · {{item.title}}</option>
          <option :value="pages.length">{{t('安装后的配置与检查','Configuration and checks')}}</option>
        </select>
      </label>
    </div>
    <div class="install-progress" aria-hidden="true">
      <i v-for="(_,i) in pages" :key="i" :class="{current:index===i,confirmed:confirmed.has(i)}"/>
    </div>
    <div v-if="index===0 && firstWeights>0" class="notice">
      {{t('生成器已装好，只需补充模型？核对源码和模型根目录后，可直接执行所需的权重步骤，再回到计算环境点「重新识别」。',
        'Already installed the generator? Check the source and model roots, run only the needed weight steps, then rescan in Environments.')}}
      <button type="button" class="link" @click="visit(firstWeights)">{{t('跳到权重步骤','Go to weights')}}</button>
    </div>
    <div ref="heading" tabindex="-1" class="install-heading" aria-live="polite">
      <small v-if="page">{{index+1}} / {{pages.length}} · {{page.name}}</small>
      <h2>{{page?page.title:t('安装后的配置与检查','Configuration and checks')}}</h2>
    </div>
    <template v-if="page">
      <p>{{page.action}}</p>
      <template v-if="page.phase==='source' || page.feature.endsWith('_weights')">
        <OfficialResources :kind="page.kind"/>
        <small v-if="page.feature.endsWith('_weights')">{{t('模型目录','Model folder')}} · <code>{{generatorPaths(paths,page.kind,'shared').model_root}}</code></small>
      </template>
      <div v-if="page.phase==='inventory'" class="notice">
        <span>{{t('清单将保存到','Inventory will be saved to')}} <code>{{generatorPaths(paths,page.kind,'shared').environment_file}}</code></span>
      </div>
      <div>
        <div class="row wrap">
          <b>{{t('在目标机器的 Bash 终端执行','Run in Bash on the target host')}}</b>
          <span class="grow"/>
          <button class="button small" @click="copy"><Icon name="copy"/>{{page.feature.endsWith('_weights')&&!verifyOnly&&!offline&&page.phase!=='flow_weights'?t('复制下载命令','Copy download command'):t('复制本步命令','Copy this command')}}</button>
        </div>
        <p class="muted">{{t('点击复制，在终端右键粘贴或按 Ctrl + Shift + V，然后按回车。等待命令结束。','Copy, paste in the terminal with a right click or Ctrl + Shift + V, then press Enter. Wait for it to finish.')}}</p>
        <p v-if="copyError" class="notice warn" role="alert">{{t('无法访问剪贴板。请选中下方全部命令，手动复制。','Clipboard unavailable. Select and copy the entire block below.')}}</p>
        <pre class="code" tabindex="0">{{page.command}}</pre>
      </div>
      <div class="step-result">
        <b>{{t('怎样算通过','What to look for')}}</b>
        <p>{{page.result}}{{t(' 最后一行应单独显示 ',' The last line should read ')}}<code>{{page.marker}}</code></p>
      </div>
      <div class="step-help">
        <b>{{t('没看到通过标记？请停在这一步。','No success marker? Stop here.')}}</b>
        <p>{{page.fix}}</p>
      </div>
      <div class="row wrap">
        <button v-if="index" class="button" @click="visit(index-1)">{{t('上一步','Previous')}}</button>
        <span class="grow"/>
        <button class="button primary" data-test="confirm-install-step" @click="confirmStep">
          {{t('已看到 ','I see ')}}{{page.marker}}{{t('，继续',', continue')}}<Icon name="right"/>
        </button>
      </div>
    </template>
    <template v-else>
      <p class="notice" :class="{warn:confirmed.size!==pages.length}">
        {{t('你已确认 ','You confirmed ')}}{{confirmed.size}} / {{pages.length}}{{t(' 步。助手无法读取终端输出。请逐项核对通过标记后再配置。',' steps. The assistant cannot read your terminal. Check each success marker before configuring.')}}
      </p>
      <p v-if="!connected">{{t('请先连接计算端，选择含 bin/matcsg 的主环境目录。当前设置为 ','Connect to Core using the directory containing bin/matcsg. Current path ')}}<code>{{core}}</code></p>
      <div v-if="purpose!=='install' && (returnToForm || alreadySaved)" class="row wrap">
        <button class="button" @click="visit(pages.length-1)">{{t('上一步','Previous')}}</button>
        <button v-if="returnToForm" class="button primary" @click="emit('configure',generators[0])">{{t('返回配置并重新检查','Return and check again')}}</button>
        <button v-else class="button primary" @click="emit('recheck')">{{t('返回并重新识别模型','Return and rescan models')}}</button>
      </div>
      <template v-else>
      <section v-for="kind in generators" :key="kind" class="setup-review">
        <h3>{{generatorNames[kind]}}</h3>
        <dl v-if="kind==='tcsp'"><dt>{{t('TCSP 数据根目录','TCSP data root directory')}}</dt><dd>{{generatorPaths(paths,kind,'formula').resource_root}}</dd></dl>
        <dl v-else>
          <template v-if="purpose==='install'"><dt>{{t('独立环境','Environment')}}</dt><dd>{{generatorPaths(paths,kind,'shared').environment}}</dd></template>
          <dt>{{t('项目目录','Project folder')}}</dt><dd>{{generatorPaths(paths,kind,'shared').source_root}}</dd>
          <dt>{{t('模型目录','Model folder')}}</dt><dd>{{generatorPaths(paths,kind,'shared').model_root}}</dd>
        </dl>
        <button v-if="connected" class="button primary" @click="emit('configure',kind)">{{t('带入路径并配置 ','Configure with these paths · ')}}{{generatorNames[kind]}}</button>
      </section>
      <ol class="install-finish">
        <li v-if="generators.length">{{t('打开「配置结构生成器」，用一个名称保存这套环境。已配置过的生成器补齐模型后，点「重新识别」即可。','Open Configure structure generator and save one profile for this installation. For an existing profile, rescan after adding models.')}}</li>
        <li v-if="features.some(k=>['ase','symmetrix','torch_sim'].includes(k))">{{t('在「结构弛豫」中点「配置弛豫模型」，选择对应后端，填写模型文件路径。','In Relaxation, choose Configure relaxation model. Select the backend and enter the model file path.')}}</li>
        <li v-if="generators.length">{{t('检查路径和模型列表，核对后点「保存配置」。','Check paths and available models before clicking Save configuration.')}}</li>
        <li>{{t('回到「按任务检查」，选择配置后点「检查软件与依赖」，核对生成器连接组件和模型文件。此步骤不申请计算节点。','Under Check by task, select the configuration and click Check software and dependencies. This verifies the generator connector and files without allocating a node.')}}</li>
        <li>{{t('如需验证 GPU，选好资源后点「申请并检查计算节点」。准备单样本试算只会打开表单，确认提交后才运行。','To verify GPUs, choose resources and click Request and check compute node. A one-sample trial opens a form and runs only after submission.')}}</li>
      </ol>
      <div class="row wrap">
        <button class="button" @click="visit(pages.length-1)">{{t('上一步','Previous')}}</button>
        <button class="button" @click="emit('recheck')">{{t('返回并重新检查环境','Return and recheck environment')}}</button>
      </div>
      </template>
    </template>
  </section>
</template>
