<script setup lang="ts">
import { computed, defineAsyncComponent, ref, shallowRef } from 'vue'
import { ElDialog } from 'element-plus'
import { api, newId } from '../api'
import type { Experiment, Group } from '../api/types'
import { fixed, label, num, t, time } from '../locales'
import { active, activeTask, connected, create, current, demo, environment, experiments, go, loadList, matchesExperiment, refresh, report, runTitle, selected, totals } from '../stores/workspace'
import Icon from '../components/Icon.vue'
import Badge from '../components/Badge.vue'
import RunTable from '../components/RunTable.vue'
import ExperimentFiles from '../components/ExperimentFiles.vue'
import AutomaticSummary from '../components/AutomaticSummary.vue'

const ResourceMonitor = defineAsyncComponent(() => import('../components/ResourceMonitor.vue'))
const Logs = defineAsyncComponent(() => import('./Logs.vue'))
const tab = ref('overview')
const tabs = computed(() => [
  ['overview', t('实验概览','Experiment overview')],
  ['usage', t('资源监控','Resources')],
  ['logs', t('计算日志','Calculation logs')],
])
const search = ref('')
const filter = ref('')
const sort = ref('created')
const rows = computed(() => experiments.value.filter(e =>
  (!filter.value || e.state?.status === filter.value) &&
  matchesExperiment(e, search.value)
).sort((a, b) => sort.value === 'name' ? a.name.localeCompare(b.name) : sort.value === 'count' ?
  totals(b).attempted - totals(a).attempted : b.created.localeCompare(a.created)))
const busy = ref(false)
const registering = ref(false)
const runPath = ref('')
const name = ref('')
const importId = ref(newId())
const searchTask = ref('')
const tasks = computed(() => current.value?.state?.tasks.filter(row =>
  (row.formula || row.task_id || '').toLowerCase().includes(searchTask.value.toLowerCase())) || [])
const compare = ref(false)
const comparison = shallowRef<{ run: Experiment; groups: Group[]; incomplete: boolean }[]>([])
const composition = ref('')
const formulas = computed(() => Array.from(new Set(comparison.value.flatMap(row => row.groups.map(g => g.composition)))).sort())
const conditionRows = computed(() => comparison.value.flatMap(row => row.groups.filter(g => g.composition === composition.value)
  .map(group => ({ ...row, group }))))
async function openComparison() {
  compare.value = true
  comparison.value = []
  composition.value = ''
  const results: typeof comparison.value = []
  try {
    for (const run of rows.value) {
      if (!compare.value) return
      const entry = await api<{ groups: Group[]; incomplete: boolean }>(`/experiments/${run.id}/summary`)
      results.push({ run, ...entry })
    }
    comparison.value = results
    composition.value = formulas.value.find(f => results.filter(row => row.groups.some(g => g.composition === f)).length > 1) || formulas.value[0] || ''
  } catch (error) { report(error) }
}
async function register() {
  busy.value = true
  try {
    const row = await api<Experiment>('/experiments/import', { id: importId.value, environment: environment.value, name: name.value, path: runPath.value })
    registering.value = false
    await loadList()
    selected.value = row.id
  } catch (error) { report(error) }
  finally { busy.value = false }
}
async function act(action: 'stop' | 'resume' | 'forget' | 'reset') {
  const messages = {
    stop: t('停止整个实验？已完成的候选会保留。', 'Stop this entire experiment? Committed candidates will be kept.'),
    resume: t('使用原始配置续跑？', 'Resume using the original settings?'),
    forget: t('移除本机登记及索引？计算文件会保留。', 'Forget local registration and index? Run files will remain.'),
    reset: t('清除并重新同步本机候选索引？', 'Clear and rebuild the local candidate index?'),
  }
  const e = current.value
  if (!e || !confirm(e.name + '\n' + messages[action])) return
  busy.value = true
  const url = '/experiments/' + e.id
  try {
    if (action === 'forget' || action === 'reset') {
      await api(url + '?forget=' + (action === 'forget'), undefined, 'DELETE')
      if (action === 'reset') await refresh(true)
    } else {
      await api(url + '/' + action, { confirmed: true, request_id: newId() })
    }
    await loadList()
  } catch (error) { report(error) }
  finally { busy.value = false }
}
</script>
<template>
  <div class="card">
    <div class="filters">
      <label class="input-icon"><Icon name="search"/><input v-model="search" :placeholder="t('搜索实验、体系或方法','Find name, formula or method')"></label>
      <select v-model="filter" :aria-label="t('状态','Status')">
        <option value="">{{t('全部状态','All states')}}</option>
        <option v-for="state in ['RUNNING','PENDING','STOPPED','DONE','FAILED','UNKNOWN']" :key="state" :value="state">{{label(state)}}</option>
      </select>
      <select v-model="sort" :aria-label="t('排序','Order')">
        <option value="created">{{t('最新创建','Newest')}}</option>
        <option value="name">{{t('按名称','Name')}}</option>
        <option value="count">{{t('按尝试次数','Attempt count')}}</option>
      </select>
      <span class="grow"></span>
      <button class="button" @click="openComparison" :disabled="rows.length<2"><Icon name="analysis"/>{{ t('对比实验','Compare') }}</button>
      <button v-if="!demo" class="button" :disabled="!connected" @click="name=runPath='';importId=newId();registering=true"><Icon name="plus"/>{{t('登记已有运行','Register a run')}}</button>
    </div>
    <RunTable :items="rows"/>
  </div>
  <section class="card space padded" v-if="current && rows.some(e=>e.id===current?.id)">
    <div class="row wrap">
      <h2>{{current.name}}</h2><Badge :state="current.state?.status"/>
      <span class="grow"></span>
      <button v-if="current.settings" class="button" :disabled="!connected" @click="create(current.settings)"><Icon name="copy" :size="15"/>{{t('复制','Copy')}}</button>
      <button v-if="!current.imported && active(current)" class="button danger" @click="act('stop')" :disabled="busy||!connected||current.state?.status==='UNKNOWN'">{{t('停止','Stop')}}</button>
      <button v-if="!current.imported && ['STOPPED','FAILED'].includes(current.state?.status||'')" class="button" @click="act('resume')" :disabled="busy||!connected">{{t('续跑','Resume')}}</button>
      <button class="button primary" @click="go('analysis')">{{label('analysis')}}<Icon name="right"/></button>
    </div>
    <div class="experiment-tabs" role="tablist" :aria-label="t('实验详情','Experiment details')">
      <button v-for="[key,title] in tabs" :key="key" role="tab" :aria-selected="tab===key" @click="tab=key">{{title}}</button>
    </div>
    <ResourceMonitor v-if="tab==='usage'" :key="current.id" :run="current"/>
    <Logs v-else-if="tab==='logs'" :key="current.id"/>
    <template v-else>
    <p class="muted space">{{ t('上次同步','Last synced') }} {{time(current.state?.updated)}} · {{num(current.systems.length)}} {{t('个体系','systems')}} · {{current.run_id}}</p>
    <p class="notice warn space" v-if="current.state?.scheduler_errors.length">{{current.state.scheduler_errors.join(' · ')}}</p>
    <div class="notice warn space" v-if="current.state?.status==='DONE' && current.mode!=='generate' && !totals(current).converged">
      {{t('运行已达到停止条件，但没有收敛结构。请查看候选和日志。','The run finished without converged structures. Inspect candidates and logs.')}}
    </div>
    <AutomaticSummary v-if="current.resources?.automatic" :budget="current.resources" :run="current"/>
    <ExperimentFiles :key="current.id" :run="current" @logs="tab='logs'"/>
    <div class="filters inset"><input v-model="searchTask" :placeholder="t('搜索体系','Find system')"></div>
    <div class="table-scroll limited">
      <table>
        <thead><tr><th>{{t('体系','System')}}</th><th>Slurm</th><th>{{t('状态','Status')}}</th><th>{{t('已尝试','Attempted')}}</th><th>{{t('收敛','Converged')}}</th><th>{{t('失败','Failed')}}</th><th>{{t('用时','Time')}} (s)</th><th></th></tr></thead>
        <tbody>
          <tr v-for="row in tasks" :key="row.formula||row.task_id">
            <td><b>{{row.formula||row.task_id}}</b></td><td>
              <details v-if="row.job_ids && row.job_ids.length>1"><summary>{{row.job_ids.length}} {{t('个作业','jobs')}}</summary>{{row.job_ids.join(', ')}}</details>
              <template v-else>{{row.job_id||'—'}} {{row.scheduler_state}}</template>
            </td>
            <td><Badge :state="row.status"/><small>{{row.reason || row.activity?.name}}</small></td><td>{{num(row.attempted)}}</td>
            <td>{{num(row.converged)}}</td><td>{{num(row.failed)}}</td><td>{{fixed(row.wall_seconds,2)}}</td>
            <td><button class="link" @click="activeTask=row.formula||row.task_id||'';tab='logs'">{{t('日志','Logs')}}</button></td>
          </tr>
        </tbody>
      </table>
    </div>
    <details class="space"><summary>{{t('配置、版本与本机索引','Configuration, versions and local index')}}</summary>
      <pre class="code">{{JSON.stringify({settings:current.settings,run_dir:current.run_dir,software:current.software,config_hash:current.config_hash,models:current.model_hashes},null,2)}}</pre>
      <div class="row">
        <button v-if="!demo" class="button" :disabled="busy||!connected" @click="act('reset')">{{t('重建索引','Reindex')}}</button>
        <button class="button danger" :disabled="busy" @click="act('forget')">{{t('移除本地登记','Forget locally')}}</button>
      </div>
    </details>
    </template>
  </section>
  <ElDialog v-model="registering" :title="t('只读登记已有运行','Register a read-only run')" width="min(540px,94vw)" append-to-body>
    <form class="stack" @submit.prevent="register">
      <label>{{t('实验名称','Name')}}<input v-model="name" maxlength="150"></label>
      <label>{{t('计算端的绝对路径（含 run.json 的目录）','Absolute directory containing run.json on the computing host')}}<input v-model="runPath" required></label>
      <p>{{t('命令行运行的记录和输出目录都须位于默认工作区或已登记的历史目录内。','For command-line runs, both the run and output folders must be in the default workspace or a registered history folder.')}}</p>
      <p>{{t('要找回工作台创建的实验，请到「计算环境」点击「恢复计算端实验登记」。','To recover an experiment created in the workbench, use Environments → Restore experiment registrations.')}}</p>
      <button class="button primary" :disabled="busy">{{t('登记并同步','Register and sync')}}</button>
    </form>
  </ElDialog>
  <ElDialog v-model="compare" :title="t('对比当前筛选的实验','Compare filtered experiments')" width="min(1000px,94vw)" append-to-body>
    <p>{{t('按实验单独统计，收敛率分母为已尝试次数。不同模型和组成不合并排名。','Rates use attempts per experiment. Different models and compositions are ranked separately.')}}</p>
    <div class="table-scroll space"><table>
      <thead><tr><th>{{t('实验','Experiment')}}</th><th>{{t('方法','Method')}}</th><th>{{t('已尝试','Attempted')}}</th><th>{{t('收敛率','Convergence')}}</th><th>{{t('各体系累计用时','Summed system time')}} (s)</th></tr></thead>
      <tbody><tr v-for="e in rows" :key="e.id"><td>{{e.name}}</td><td>{{runTitle(e)}} / {{e.backend||'—'}}</td>
        <td>{{num(totals(e).attempted)}}</td><td>{{e.backend && totals(e).attempted ? (totals(e).converged*100/totals(e).attempted).toFixed(1)+'%' : '—'}}</td>
        <td>{{e.state?.tasks.every(r=>r.wall_seconds!=null)?fixed(e.state.tasks.reduce((s,r)=>s+r.wall_seconds!,0),2):'—'}}</td></tr></tbody>
    </table></div>
    <template v-if="formulas.length">
      <div class="row space">
        <h3>{{t('各体系独立统计','By composition')}}</h3>
        <select v-model="composition" :aria-label="t('对比组成','Compare composition')">
          <option v-for="formula in formulas" :key="formula">{{formula}}</option>
        </select>
      </div>
      <div class="table-scroll space"><table>
        <thead><tr><th>{{t('实验 / 任务','Experiment / task')}}</th><th>{{t('模型摘要','Model hash')}}</th><th>P (GPa)</th>
          <th>{{label('CONVERGED')}}</th><th>{{t('最低焓','Min H')}} (eV/atom)</th></tr></thead>
        <tbody><tr v-for="{run,group,incomplete} in conditionRows" :key="run.id+group.task">
          <td>{{run.name}}<small>{{ group.task }}</small></td>
          <td :title="run.model_hashes.join(', ')">{{run.model_hashes.map(hash=>hash.slice(0,10)).join(', ')||'—'}}</td>
          <td>{{run.pressure??'—'}}</td>
          <td>{{num(group.converged)}} / {{num(group.attempted)}}</td>
          <td>{{incomplete?t('同步中','Indexing'):fixed(group.minimum,6)}}</td>
        </tr></tbody>
      </table></div>
      <p class="muted space">{{t('仅比较相同组成、模型和计算条件下的焓。结果按实验顺序列出。','Compare enthalpy only under identical composition, model and calculation conditions. Listed in experiment order.')}}</p>
    </template>
  </ElDialog>
</template>
