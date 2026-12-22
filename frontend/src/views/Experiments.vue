<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, toRefs, watch } from 'vue'
import { ElDialog } from 'element-plus'
import { api, newId } from '../api'
import type { Experiment, Group } from '../api/types'
import { fixed, label, num, t } from '../locales'
import { moduleOf } from '../modules'
import { canRecycle, connected, demo, environment, experiments, loadList, matchesExperiment, openExperiment, panel, report, runTitle, totals } from '../stores/workspace'
import { experimentList } from '../stores/lists'
import Icon from '../components/Icon.vue'
import RunTable from '../components/RunTable.vue'
import RecycleDialog from '../components/RecycleDialog.vue'

const scope = panel.value
const list = experimentList(environment.value, scope)
const { search, filter, sort } = toRefs(list)
const checks = ref<string[]>([])
const targets = ref<Experiment[]>([])
const rows = computed(() => experiments.value.filter(e =>
  (scope === 'experiments' || moduleOf(e)?.list === scope) &&
  (!filter.value || (e.state?.status ?? 'UNKNOWN') === filter.value) &&
  matchesExperiment(e, search.value)
).sort((a, b) => sort.value === 'name' ? a.name.localeCompare(b.name) : sort.value === 'count' ?
  totals(b).attempted - totals(a).attempted : b.created.localeCompare(a.created)))
const checked = computed(() => rows.value.filter(row => checks.value.includes(row.id) && canRecycle(row)))
watch(rows, () => { checks.value = checked.value.map(row => row.id) })
function rememberPage() {
  if (panel.value === scope) list.pageScroll = window.scrollY
}
onMounted(() => {
  window.scrollTo(0, list.pageScroll)
  window.addEventListener('scroll', rememberPage, { passive: true })
})
onBeforeUnmount(() => window.removeEventListener('scroll', rememberPage))
const busy = ref(false)
const registering = ref(false)
const runPath = ref('')
const name = ref('')
const importId = ref(newId())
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
    openExperiment(row.id)
  } catch (error) { report(error) }
  finally { busy.value = false }
}
</script>
<template>
  <div class="card experiment-list">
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
    <div v-if="checked.length" class="selection-strip row wrap">
      <b>{{t('已选择','Selected')}} {{checked.length}}</b>
      <button class="link" @click="checks=[]">{{t('取消选择','Clear selection')}}</button>
      <span class="grow"/>
      <button class="button danger small" @click="targets=checked"><Icon name="trash" :size="15"/>{{label('moveToBin')}}</button>
    </div>
    <RunTable :items="rows" v-model:checks="checks" v-model:scroll="list.scroll" @trash="targets=[$event]"/>
  </div>
  <RecycleDialog v-model="targets" @moved="checks=[]"/>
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
