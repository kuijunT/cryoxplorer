<script setup lang="ts">
import { computed, reactive, ref, shallowRef, watch } from 'vue'
import { ElDialog, ElMessage, ElSwitch } from 'element-plus'
import { api, newId } from '../api'
import type { Experiment, Plan, Settings } from '../api/types'
import { label, num, t } from '../locales'
import { capabilities, config, connect, connected, demo, draft, environment, experiments, failure, go, host, loadList, report } from '../stores/workspace'
import SeedEditor from '../components/SeedEditor.vue'
import Icon from '../components/Icon.vue'

const source = draft.value
const caps = capabilities.value
const steps = computed(() => [label('environments'), t('研究体系', 'Systems'), t('生成方法', 'Generator'), t('弛豫与资源', 'Relaxation & resources'), t('确认提交', 'Review')])
const step = ref(0)
const plan = shallowRef<Plan>()
const busy = ref(false)
const envChoice = ref(environment.value)
const name = ref(source?.name ? source.name + (source.stage ? t(' 再弛豫', ' refinement') : t(' 副本', ' copy')) : '')
const formulas = ref(source?.formulas?.join('\n') || '')
const seed = ref(source?.seed ?? caps?.seed ?? '')
const profile = ref(source?.profile || '')
const replay = ref(source?.replay || '')
const profileInfo = computed(() => caps?.profiles.find(p => p.name === profile.value))
const taskProfile = computed(() => profileInfo.value?.kind === 'task')
const separateRelaxation = computed(() => !!replay.value || (!!profileInfo.value && profileInfo.value.generator !== 'airss'))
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
const count = ref(source?.options.num_structures ?? 10)
const chunk = ref(source?.options.chunk_size ?? 1)
const workers = ref(source?.workers ?? 1)
const timeout = ref(source?.options.candidate_timeout ?? caps?.timeout ?? 600)
const budget = ref<number | ''>(source?.options.max_running_time ?? '')
const models = computed(() => Object.entries(caps?.models || {}).filter(([, ok]) => ok).map(([key]) => key))
const relax = ref(source ? !!source.relaxation.backend : !!models.value.length)
const params = reactive({
  optimizer: 'FIRE', max_iterations: 200, fmax: 0.1, pressure_gpa: 0.001, omp_num_threads: 1, mkl_num_threads: 1,
  device: 'cpu', batch_size: 1, keep: false, backend: 'symmetrix', ...caps?.relaxation,
  model: models.value[0] || '', ...source?.relaxation,
})
const defaults = source ? undefined : host.value?.defaults
const slurm = ref(!!caps?.slurm_only || !!source?.slurm || defaults?.execution === 'slurm')
const scheduler = reactive<Record<string, string | number>>({
  partition: '', account: '', time_limit: '', memory: '', gres: '', cpus_per_task: '', ...defaults?.slurm, ...source?.slurm,
})
type NodeReport = Pick<NonNullable<typeof caps>, 'python' | 'core' | 'cpus' | 'tools' | 'models' | 'packages'> & {
  node: string; job: string; visible_gpus: number | null
}
const nodeReport = shallowRef<NodeReport>()
const missingCuda = computed(() => params.backend === 'symmetrix' && params.device === 'cuda'
  && (slurm.value ? nodeReport.value : caps)?.tools['libcudart.so'] === false)
const probeOptions = computed(() => Object.fromEntries(['partition', 'account', 'gres']
  .filter(key => scheduler[key]).map(key => [key, scheduler[key]])))
watch(probeOptions, () => { nodeReport.value = undefined })
async function checkNode() {
  if (busy.value || !confirm(t('使用当前分区、账户和 GPU 配额，申请 1 个 CPU，最多 1 分钟。继续？',
    'Allocate 1 CPU for up to 1 minute with the selected partition, account and GPU resources?'))) return
  busy.value = true
  const slurm = probeOptions.value
  try {
    const result = await api<NodeReport>(`/environments/${environment.value}/probe`, { confirmed: true, slurm })
    if (slurm === probeOptions.value) nodeReport.value = result
  } catch (error) { report(error) }
  finally { busy.value = false }
}
const templateName = ref('')
const saving = ref(false)
const seedEditor = ref<InstanceType<typeof SeedEditor>>()
const uid = ref(newId())
const settings = computed<Settings>(() => ({
  name: name.value.trim(),
  ...(!taskProfile.value ? { formulas: systems.value } : {}),
  ...(replay.value ? { replay: replay.value } : profile.value ? { profile: profile.value } : { seed: seed.value }),
  ...(source?.stage ? { stage: source.stage } : {}),
  workers: workers.value,
  options: {
    num_structures: count.value, candidate_timeout: timeout.value, chunk_size: chunk.value,
    ...(budget.value !== '' ? { max_running_time: budget.value } : {})
  },
  relaxation: relax.value ? { ...params, batch_size: params.backend === 'torch_sim' ? params.batch_size : 1 }
    : { omp_num_threads: params.omp_num_threads, mkl_num_threads: params.mkl_num_threads },
  ...(slurm.value ? { slurm: Object.fromEntries(Object.entries(scheduler).filter(([, v]) => v !== '')) } : {}),
}))
const systemCount = computed(() => new Set(checked.value.length ? checked.value.filter(Boolean) : systems.value).size)
const potential = computed(() => taskProfile.value ? null : systemCount.value * count.value)
const duplicates = computed(() => systems.value.length - new Set(systems.value).size)
const simplePreview = computed(() => systems.value.length > 8 ? systems.value.slice(0, 8).join(' · ') + ' …' : systems.value.join(' · '))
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
    config.value.templates = await api('/templates', { name: templateName.value, value: settings.value })
    saving.value = false
    ElMessage.success(t('模板已保存', 'Template saved'))
  } catch (error) { report(error) }
}
async function inspectFormulas() {
  const previous = formulas.value
  const rows = await api<(string | null)[]>('/formulas/validate', { environment: environment.value, formulas: systems.value })
  if (previous !== formulas.value) throw Error(t('化学式已变化，请重新检查。', 'Formula input changed. Check again.'))
  checked.value = rows
  if (rows.includes(null)) throw Error(t('请修正标记的无效化学式。', 'Correct the flagged formulas.'))
}
async function next() {
  if (busy.value) return
  failure.value = ''
  busy.value = true
  try {
    if (step.value === 0 && envChoice.value !== environment.value) {
      await connect(envChoice.value)
      return
    }
    if (step.value === 0 && !name.value.trim()) throw Error(t('请填写实验名称', 'Enter an experiment name'))
    if (step.value === 1 && !taskProfile.value && !systems.value.length) throw Error(t('请输入化学式', 'Enter chemical formulas'))
    if (step.value === 1 && !taskProfile.value) await inspectFormulas()
    if (step.value === 2 && (seedEditor.value?.issues.length || (seedEditor.value && !seed.value.trim()))) {
      throw Error(t('请修正种子参数', 'Review the seed parameters'))
    }
    const data = { environment: environment.value, id: uid.value, settings: settings.value }
    if (step.value === 3) {
      plan.value = await api<Plan>('/experiments/validate', data)
    } else if (step.value === 4 && plan.value) {
      const entry = await api<Experiment>('/experiments', { ...data, preview: plan.value.preview })
      await loadList()
      go('experiments', entry.id)
      ElMessage.success(t('实验已登记', 'Experiment registered'))
      return
    }
    step.value++
    window.scrollTo(0, 0)
  } catch (error) { report(error) }
  finally { busy.value = false }
}
function back(to: number) {
  if (to < step.value && !busy.value) {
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
    <div class="steps card">
      <button v-for="(s,i) in steps" :key="i" @click="back(i)" :title="s" :aria-current="i===step?'step':undefined" :disabled="i>=step" :class="{current:i===step,complete:i<step}">
        <span><Icon v-if="i<step" name="check" :size="16"/><template v-else>{{i+1}}</template></span>{{s}}
      </button>
    </div>
    <div class="wizard">
      <form class="card padded" @submit.prevent="next">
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
              <label>{{ t('执行方式','Execution') }}
                <select v-model="slurm">
                  <option :value="false" :disabled="caps.slurm_only">{{ t('直接计算','Direct execution') }}</option>
                  <option :value="true">Slurm</option>
                </select>
              </label>
              <p v-if="slurm" class="notice warn">{{ t('当前检查的是登录节点。可在第 4 步单独申请计算节点检查。','Current checks cover the login node. Step 4 offers a separate compute-node check.') }}</p>
              <p v-else-if="caps.supervisor==='session' && host?.kind==='ssh'" class="notice warn">{{ t('服务器可能在注销时终止进程。请先用短任务验证，或使用 Slurm。','Logout may end processes on this host. Test a short run first or use Slurm.') }}</p>
              <div class="chips"><span v-for="(ok,k) in caps.tools" :key="k" :class="{missing:!ok}">{{k}} {{ok?'✓':'—'}}</span></div>
            </template>
            <div class="notice" v-else>{{ t('演示模式只生成模拟记录，无需计算环境。','Demo mode generates illustrative records only. No computation is started.') }}</div>
          </div>
        </section>
        <section v-else-if="step===1" class="stack">
          <h2>{{ t('输入研究体系','Define research systems') }}</h2>
          <p class="notice" v-if="source?.stage">{{ t('固定输入为选中的已弛豫结构','Frozen input from selected relaxed structures') }} · {{source.stage}}</p>
          <label v-if="!demo && !source?.stage">{{ t('输入类型','Input source') }}
            <select v-model="profile" @change="replay=''">
              <option value="">{{t('化学式 · AIRSS','Formulas · AIRSS')}}</option>
              <option v-for="p in caps.profiles" :key="p.name" :value="p.name" :disabled="!p.available">
                {{p.name}} · {{p.generator}} · {{p.kind}}
              </option>
            </select>
          </label>
          <label v-if="!demo && !profile && !source?.stage">{{t('重放已生成的固定组成候选','Replay existing fixed-composition candidates')}}
            <select v-model="replay" @change="relax=true">
              <option value="">{{t('不重放','No replay')}}</option>
              <option v-for="e in experiments.filter(e=>!e.task_run)" :key="e.id" :value="e.id">{{e.name}}</option>
            </select>
          </label>
          <div class="notice" v-if="taskProfile">{{t('任务和组成由已登记的任务 YAML 提供。','Tasks and compositions come from the registered task YAML.')}}</div>
          <p v-else-if="source?.stage">{{simplePreview}} · {{source.options.num_structures}} {{ t('个结构','structures') }}</p>
          <template v-else>
            <div class="row"><b>{{ t('化学式','Chemical formulas') }}</b><span class="grow"></span>
              <button type="button" class="button small" :disabled="busy||!systems.length" @click="inspectFormulas().catch(report)">{{t('检查输入','Check input')}}</button>
              <label class="button small"><Icon name="upload"/>{{t('导入 CSV','Import CSV')}}<input type="file" accept=".csv" hidden @change="importCSV"></label>
            </div>
            <textarea v-model="formulas" rows="6" data-test="formulas" required :placeholder="t('每行一个化学式，或以逗号、空格分隔','One per line, comma or space separated')"></textarea>
            <small>{{ t('CSV 必须包含 formula 列。将按计算核心的标准化结果合并重复项。','CSV requires a formula column. Core normalization merges duplicates.') }}</small>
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
          <label>{{ t('每个体系的候选数或尝试上限','Candidates or maximum attempts per system') }}
            <input v-model.number="count" :readonly="!!source?.stage" required type="number" min="1" data-test="attempts">
          </label>
          <small>{{ t('AIRSS 包含失败尝试。其他生成方法的可用候选数可能小于请求数。','AIRSS includes failed attempts. Other generators may yield fewer candidates than requested.') }}</small>
        </section>
        <section v-else-if="step===2">
          <div v-if="replay || profileInfo" class="stack">
            <h2>{{replay?t('重放候选','Replay'):profileInfo?.generator}}</h2>
            <p>{{t('计算端已登记资源','Registered resource')}} · {{replay || profile}}</p>
            <p>{{t('源文件保留在计算环境中，提交时校验。','Source files stay on the computing host and are checked before submission.')}}</p>
          </div>
          <SeedEditor v-else ref="seedEditor" v-model="seed" :defaults="caps.seed"/>
        </section>
        <section v-else-if="step===3">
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
                <option v-for="m in models" :key="m">{{m}}</option></select>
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
              <small v-if="!separateRelaxation">{{t('AIRSS 直接搜索逐个弛豫。批量弛豫请先生成，再重放。','AIRSS search relaxes individually. Generate first, then replay for batches.')}}</small>
              <small v-else>{{t('每次最多处理','At most')}} {{Math.min(chunk,params.batch_size,count)}} {{t('个，受每批尝试数限制。','at once, limited by the chunk size.')}}</small>
            </label>
            <p class="notice warn" v-if="params.backend==='torch_sim'">{{t(
              '请先用一个候选核对 AP 的输出。部分 AP 版本在使用 torch_sim 时未在 RES 中写出收敛标记，这些结果将记为无效。',
              'Test one candidate first. Some AP torch_sim integrations omit the RES convergence flag. Such results are marked invalid.'
            )}}</p>
            <label>{{t('保留可用的弛豫轨迹','Keep available trajectories')}}<ElSwitch v-model="params.keep"/></label>
          </div>
          <p class="notice space" v-else>{{ t('只生成初始候选，不执行弛豫。','Generate initial candidates only.') }}</p>
          <h3 class="section-title">{{t('计算资源','Resources')}}</h3>
          <div class="fields">
            <label>{{t('并发体系数','Concurrent systems')}}<input v-model.number="workers" type="number" min="1" required></label>
            <label>{{t('每批尝试数','Attempts per chunk')}}<input v-model.number="chunk" type="number" min="1" required></label>
            <label>OpenMP {{t('线程','threads')}}<input v-model.number="params.omp_num_threads" type="number" min="1" required></label>
            <label>MKL {{t('线程','threads')}}<input v-model.number="params.mkl_num_threads" type="number" min="1" required></label>
            <label>{{t('候选超时','Candidate timeout')}} (s)<input v-model.number="timeout" type="number" min="0" step="any" required></label>
            <label>{{t('每体系总时限','Time per system')}} (s)<input v-model.number="budget" type="number" min="0" step="any" :placeholder="t('不限','Unlimited')"></label>
          </div>
          <template v-if="slurm">
            <h3 class="section-title">Slurm</h3>
            <div class="fields">
              <label v-for="(_,key) in scheduler" :key="key">{{label(key)}}
                <input v-if="key==='cpus_per_task'" type="number" min="1" v-model.number="scheduler[key]">
                <input v-else v-model.trim="scheduler[key]" :placeholder="key==='gres'?'gpu:1':key==='time_limit'?'01:00:00':key==='memory'?'4G':''">
              </label>
            </div>
            <button type="button" class="button small space" :disabled="busy||!caps.tools.srun" @click="checkNode">
              {{t('申请计算节点检查','Check a compute node')}}
            </button>
            <p class="muted space">{{ t('可选。使用 srun 检查工具和模型可见性，实际计算时才加载权重。','Optional srun probe of tool and model visibility. Weights load during computation.') }}</p>
            <template v-if="nodeReport">
              <p class="space">{{nodeReport.node}} · {{nodeReport.job}} · Python {{nodeReport.python}} · Core {{nodeReport.core}}</p>
              <p>CPU {{nodeReport.cpus}} · GPU {{nodeReport.visible_gpus??t('未验证','Not verified')}}</p>
              <div class="chips space">
                <span v-for="(available,key) in {...nodeReport.tools,...nodeReport.models}" :key="key" :class="{missing:!available}">{{key}} {{available?'✓':'—'}}</span>
              </div>
              <pre class="code">{{JSON.stringify(nodeReport.packages,null,2)}}</pre>
            </template>
          </template>
        </section>
        <section v-else-if="plan" class="stack">
          <h2>{{ t('核对计算配置','Review configuration') }}</h2>
          <div class="notice">{{t('预检通过。尚未启动计算。','Preflight passed. No job has started.') }}</div>
          <p>{{t('标准化体系','Normalized systems')}} · {{plan.systems.join(' · ')}}</p>
          <p v-if="plan.normalized.length>plan.systems.length" class="notice warn">{{ t('已合并重复项','Merged duplicates') }} · {{plan.normalized.length-plan.systems.length}}</p>
          <div class="readout">{{t('控制目录','Run directory')}}<code>{{plan.run_dir}}</code>{{t('结构目录','Output directory')}}<code>{{plan.output_dir}}</code></div>
          <p v-if="plan.seed">{{t('第一个体系的最终种子文件','Final seed for the first system')}}</p>
          <pre v-if="plan.seed" class="code">{{plan.seed}}</pre>
          <details><summary>{{ t('完整设置及配置摘要','All settings and configuration hash') }}</summary><pre class="code">{{JSON.stringify(settings,null,2)}}{{'\n'}}{{plan.config_hash}}</pre></details>
        </section>
        <footer class="form-actions">
          <button type="button" class="button" :disabled="busy" @click="step ? back(step-1) : go('overview')">{{step?t('上一步','Back'):t('取消','Cancel')}}</button>
          <span class="grow"></span>
          <button class="button primary" type="submit" :disabled="busy" data-test="next">
            {{busy?t('处理中…','Working…'):step===4?(demo?t('启动演示','Start demo'):t('确认并提交','Confirm and submit')):step===3?t('检查参数','Validate'):t('下一步','Next')}}<Icon name="right" :size="16"/>
          </button>
        </footer>
      </form>
      <aside class="card padded summary">
        <h3>{{ t('实验摘要','Experiment summary') }}</h3>
        <dl>
          <dt>{{label('environments')}}</dt><dd>{{demo?t('演示环境','Demo mode'):host?.name}} {{slurm?'· Slurm':''}}</dd>
          <dt>{{t('生成器','Generator')}}</dt><dd>{{replay?t('重放','Replay'):profileInfo?.generator ||'AIRSS'}}</dd>
          <dt>{{t('弛豫','Relaxation')}}</dt><dd>{{relax?(params.backend==='symmetrix'?'Symmetrix':params.backend):'—'}}</dd>
          <dt>{{t('研究体系','Systems')}}</dt><dd>{{plan?.systems.length ?? systemCount}}</dd>
          <dt>{{t('计划候选数','Planned candidates')}}</dt><dd>{{num(plan?.attempts ?? potential)}}</dd>
        </dl>
        <p class="muted">{{simplePreview}}</p>
        <button class="button space" :disabled="busy || !!seedEditor?.issues.length" @click="templateName=name;saving=true"><Icon name="save"/>{{ t('保存为模板','Save template') }}</button>
      </aside>
    </div>
    <ElDialog v-model="saving" :title="t('保存参数模板','Save template')" width="min(440px,94vw)" append-to-body>
      <label>{{t('模板名称','Template name')}}<input v-model="templateName" maxlength="120"></label>
      <button class="button primary space" :disabled="!templateName.trim()" @click="save">{{t('保存','Save')}}</button>
    </ElDialog>
  </template>
</template>
