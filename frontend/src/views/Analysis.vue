<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, toRefs, watch } from 'vue'
import { ElDialog } from 'element-plus'
import type { Candidate, Crystal as Geometry, Group, Results } from '../api/types'
import { api, exportResults, query } from '../api'
import { capabilities, candidateId, connected, create, current, demo, desktopSsh, go, refreshKey, report } from '../stores/workspace'
import { fixed, hint, label, num, t } from '../locales'
import { activeTask, chooseCandidate, position, positionNotice, selectGroup, waitingForCandidate } from '../stores/position'
import { compositionGroups, groupKey, formulaText, perPage } from '../components/compositions'
import Icon from '../components/Icon.vue'
import Crystal from '../components/Crystal.vue'
import EnergyChart from '../components/EnergyChart.vue'
import Badge from '../components/Badge.vue'

const groups = shallowRef<Group[]>([])
const { search, offset, chart, order, group_page: groupPage } = toRefs(position)
const generating = computed(() => current.value?.mode === 'generate')
const separateTasks = computed(() => !!current.value?.task_run)
const taskGroups = computed(() => groups.value.filter(g => !separateTasks.value || g.task === activeTask.value))
const attempted = computed(() => taskGroups.value.reduce((total, g) => total + g.attempted, 0))
const unclassified = computed(() => taskGroups.value.filter(g => g.composition === 'unclassified'))
const failedAttempts = computed(() => unclassified.value.reduce((sum, g) => sum + g.attempted, 0))
const filtered = computed(() => compositionGroups(groups.value, separateTasks.value ? activeTask.value : null, search.value, order.value))
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / perPage)))
const shown = computed(() => filtered.value.slice(groupPage.value * perPage, (groupPage.value+1) * perPage))
const group = computed(() => taskGroups.value.find(g => g.task === activeTask.value && g.composition === position.composition))
const top = ref<number | ''>(position.top_n || '')
const windowMeV = ref<number | ''>(position.window ?? '')
const invalid = computed(() => (top.value !== '' && (!Number.isInteger(top.value) || top.value < 1 || top.value > 100000))
  || (windowMeV.value !== '' && windowMeV.value < 0))
const results = shallowRef<Results>()
const table = ref<HTMLElement>()
const pageRequest = ref(0)
const item = shallowRef<Candidate>()
const expanded = ref(false)
const layout = ref<'flat' | 'grouped'>('grouped')
const failureGroup = computed(() => position.composition === 'unclassified')
const view = computed({
  get: () => failureGroup.value ? position.failure_view : position.view,
  set: (value: string) => {
    if (failureGroup.value) position.failure_view = value
    else position.view = value
  },
})
const views = computed(() => failureGroup.value ? ['all', 'INVALID','GENERATION_FAILED']
  : generating.value ? ['GENERATED', 'all', 'INVALID', 'GENERATION_FAILED']
  : ['ranked','all','CONVERGED','NONCONVERGED','GENERATED','INVALID','GENERATION_FAILED'])
const groupName = (g: Group) => g.composition === 'unclassified' ? t('未识别组成','Unclassified') : formulaText(g.composition)
const geometry = shallowRef<Geometry>()
const cell = computed(() => geometry.value?.relaxed || geometry.value?.initial)
const selected = ref<string[]>([])
const exporting = ref(false)
const formats = ref(['csv'])
const busy = ref(false)
const reference = ref('')
const matched = ref<Record<string, string>>({})
const scope = ref<'selected' | 'batch'>('batch')
const partial = ref(false)

function select(g: Group) {
  selectGroup(g.task, g.composition)
  expanded.value = false
  if (!views.value.includes(view.value)) view.value = 'all'
}
function changeTask(task: string) {
  activeTask.value = task
  if (filtered.value.length) select(filtered.value[0])
}
function showCandidate(row?: Candidate) {
  item.value = row
  if (!waitingForCandidate.value || row) chooseCandidate(row)
}
function rememberScroll() {
  if (table.value) position.table_scroll = Math.round(Math.max(0, table.value.scrollTop))
}
function changePage(start: number) {
  // Never show old rows under the new rank numbers while awaiting SQLite.
  results.value = item.value = undefined
  chooseCandidate()
  position.table_scroll = 0
  offset.value = start
  pageRequest.value++
}
watch([() => current.value?.id, refreshKey], async ([uid], _, onCleanup) => {
  let stale = false
  onCleanup(() => { stale = true })
  if (!uid) return
  try {
    const summary = await api<{ groups: Group[]; incomplete: boolean }>(`/experiments/${uid}/summary`)
    if (stale) return
    groups.value = summary.groups
    partial.value = summary.incomplete
    if (waitingForCandidate.value) return
    if (!group.value && filtered.value.length && (!position.composition || !partial.value)) {
      // A task selected in the overview can be on a later page of the formula list.
      const index = activeTask.value ? filtered.value.findIndex(g => g.task === activeTask.value) : 0
      if (index >= 0) {
        groupPage.value = Math.floor(index / perPage)
        select(filtered.value[index])
      }
    }
    if (group.value && !views.value.includes(view.value)) view.value = 'all'
    groupPage.value = Math.min(groupPage.value, pages.value - 1)
  } catch (error) { if (!stale) report(error) }
}, { immediate: true })
watch([search, order], () => {
  groupPage.value = 0
  if (filtered.value.length && !shown.value.some(g => g === group.value)) select(filtered.value[0])
})
watch([view, top, windowMeV], () => {
  if (!invalid.value) {
    position.top_n = top.value || 0
    position.window = windowMeV.value === '' ? null : windowMeV.value
  }
  if (!waitingForCandidate.value) chooseCandidate()
  offset.value = position.table_scroll = 0
})
watch([() => position.task, () => position.composition, view, top, windowMeV], () => {
  selected.value = []
  matched.value = {}
  item.value = undefined
  results.value = undefined
})
watch([group, view, top, windowMeV, pageRequest, waitingForCandidate], async (_, __, onCleanup) => {
  let stale = false
  onCleanup(() => { stale = true })
  const g = group.value
  if (!g || !current.value || waitingForCandidate.value) { results.value = item.value = undefined; return }
  if (invalid.value) return
  try {
    const anchor = candidateId.value || undefined
    const page = await api<Results>(`/experiments/${current.value.id}/results` + query({
      task: g.task, composition: g.composition, view: view.value, top_n: top.value || 0,
      window: windowMeV.value, offset: offset.value, anchor,
    }))
    if (stale) return
    if (page.offset != null && page.offset !== offset.value) {
      offset.value = page.offset
      position.table_scroll = 0
    }
    if (offset.value && offset.value >= page.count) {
      changePage(Math.max(0, Math.floor((page.count - 1) / 100) * 100))
      return
    }
    const chosen = page.rows.find(r => r.id === candidateId.value)
    if (anchor && !chosen && candidateId.value === anchor && !partial.value) {
      positionNotice.value = t('原候选已不在当前筛选结果中，已返回对应组成。','The selected candidate no longer matches the filters. Showing its composition.')
    }
    results.value = page
    showCandidate(chosen ?? page.rows[0])
    await nextTick()
    if (!stale && table.value) table.value.scrollTop = position.table_scroll
  } catch (error) { if (!stale) report(error) }
}, { immediate: true })
watch([() => chart.value !== 'table' && !generating.value && !failureGroup.value ? item.value?.id : undefined, connected], async ([cid], previous, onCleanup) => {
  let stale = false
  onCleanup(() => { stale = true })
  if (desktopSsh.value && !connected.value && cid && previous[0] === cid) return
  geometry.value = undefined
  if (!cid || !connected.value || !item.value?.initial || item.value.status === 'INVALID') return
  try {
    const data = await api<Geometry>(`/candidates/${cid}/structure`)
    if (!stale) geometry.value = data
  } catch (error) { if (!stale) report(error) }
})
function inspect(index: number) {
  if (chart.value === 'points' && results.value) showCandidate(results.value.rows[index])
}
function openViewer() {
  rememberScroll()
  chooseCandidate(item.value)
  go('viewer')
}
function openExport() {
  layout.value = 'grouped'
  scope.value = selected.value.length ? 'selected' : 'batch'
  formats.value = demo.value ? ['csv'] : generating.value ? ['csv', 'cell', 'cif'] : ['csv', 'cell', 'res', 'cif']
  exporting.value = true
}
async function save() {
  if (!current.value) return
  busy.value = true
  try {
    await exportResults(current.value.id, {
      layout: layout.value, formats: formats.value, ids: scope.value === 'selected' ? selected.value : [],
      view: current.value.mode === 'generate' ? 'GENERATED' : 'ranked',
      top_n: top.value || 100000, window: windowMeV.value === '' ? null : windowMeV.value,
    })
    exporting.value = false
  } catch (error) { report(error) }
  finally { busy.value = false }
}
async function compare() {
  if (!current.value || busy.value) return
  busy.value = true
  try {
    const ids = selected.value.slice()
    const answer = await api<(number | null)[]>(`/experiments/${current.value.id}/compare`, { ids, reference: reference.value })
    matched.value = Object.fromEntries(ids.map((id, i) => [id, reference.value ?
      (answer[i] === null ? t('未命中', 'Miss') : t('命中', 'Hit')) : `#${Number(answer[i]) + 1}`]))
  } catch (error) { report(error) }
  finally { busy.value = false }
}
async function nextStage() {
  const source = current.value
  const message = generating.value
    ? t('将选中的初始结构固定为重放输入？原文件保留。','Freeze the selected initial structures for replay? Source files will be retained.')
    : t('将选中的收敛结构保存为新的弛豫输入？原结果保留。', 'Save selected converged structures as input for another relaxation? The source stays unchanged.')
  if (!source || busy.value || !confirm(message)) return
  busy.value = true
  try {
    const result = await api<{ stage: string; replay: string; formula: string; count: number }>(
      `/experiments/${source.id}/stage`, { ids: selected.value })
    if (current.value?.id !== source.id) return
    create({
      name: source.name, formulas: [result.formula], stage: result.stage, replay: result.replay,
      workers: source.settings?.workers || 1, slurm: source.settings?.slurm,
      options: { ...source.settings?.options, num_structures: result.count },
      relaxation: source.settings?.relaxation.backend ? source.settings.relaxation : { backend: source.backend || 'symmetrix' },
    })
  } catch (error) { report(error) }
  finally { busy.value = false }
}
</script>
<template>
  <template v-if="current">
    <div class="notice warn space" v-if="partial">{{t('索引尚未同步完毕，排名为当前快照。','Indexing is incomplete. Rankings reflect a partial snapshot.')}}</div>
    <header class="analysis-toolbar row wrap">
      <label v-if="separateTasks && current.systems.length>1" class="inline">
        {{t('当前任务','Task')}}
        <select :value="activeTask" :aria-label="t('当前任务','Task')" @change="changeTask(($event.target as HTMLSelectElement).value)">
          <option v-for="task in current.systems" :key="task" :value="task">{{task}}</option>
        </select>
      </label>
      <b v-else-if="separateTasks">{{t('任务','Task')}} · {{activeTask}}</b>
      <span class="muted">{{num(attempted)}} {{t('次尝试','attempts')}} · {{num(taskGroups.length-unclassified.length)}} {{separateTasks?t('种组成','compositions'):t('个体系','systems')}}
        <template v-if="failedAttempts"> · {{num(failedAttempts)}} {{t('次未识别组成','unclassified attempts')}}</template>
      </span>
      <span class="grow"></span>
      <button class="button primary" :disabled="!connected||partial||!groups.length||invalid" @click="openExport"><Icon name="download" :size="16"/>{{t('导出结果','Export results')}}</button>
    </header>
    <div class="analysis-split">
      <aside class="card composition-panel" :class="{expanded}">
        <button class="composition-toggle" :aria-expanded="expanded" aria-controls="compositions" @click="expanded=!expanded">
          {{separateTasks?t('实际组成','Composition'):t('体系','System')}} · {{group?groupName(group):'—'}}<span class="grow"/><Icon name="down"/>
        </button>
        <div id="compositions">
          <div class="composition-tools">
            <h2>{{separateTasks?t('实际组成','Compositions'):t('研究体系','Systems')}}</h2>
            <label class="input-icon"><Icon name="search" :size="15"/><input type="search" v-model="search" maxlength="512" :placeholder="t('搜索化学式','Find formula')"></label>
            <select v-model="order" :aria-label="t('组成排序','Composition order')">
              <option value="formula">{{t('按化学式','By formula')}}</option>
              <option value="count">{{t('按候选数降序','Most candidates')}}</option>
            </select>
          </div>
          <div class="composition-list">
            <button v-for="g in shown" :key="groupKey(g)" :aria-pressed="g===group"
              :class="{unclassified:g.composition==='unclassified'}" @click="select(g)">
              <span>{{groupName(g)}}<small v-if="!separateTasks && g.task!==g.composition">{{g.task}}</small></span>
              <small>{{num(g.attempted)}}</small>
            </button>
            <p class="empty" v-if="!shown.length">{{t('暂无匹配的组成','No matching compositions')}}</p>
          </div>
          <div v-if="pages>1" class="row group-pages">
            <button class="icon" :aria-label="t('上一页组成','Previous compositions')" :disabled="!groupPage" @click="groupPage--"><Icon name="back" :size="15"/></button>
            <small>{{groupPage+1}} / {{pages}}</small>
            <button class="icon" :aria-label="t('下一页组成','Next compositions')" :disabled="groupPage+1>=pages" @click="groupPage++"><Icon name="right" :size="15"/></button>
          </div>
        </div>
      </aside>
      <section v-if="group" class="card candidate-panel">
        <header class="card-head wrap">
          <div>
            <h2>{{groupName(group)}}</h2>
            <p class="plot-title">
              {{num(group.attempted)}} {{t('次尝试','attempts')}} ·
              {{generating?num(group.generated)+' '+label('GENERATED'):num(group.converged)+' '+label('CONVERGED')+' ('+fixed(100*group.converged/group.attempted,1)+'%)'}}
              <template v-if="group.nonconverged"> · {{num(group.nonconverged)}} {{label('NONCONVERGED')}}</template>
              <template v-if="group.invalid"> · {{num(group.invalid)}} {{label('INVALID')}}</template>
              <template v-if="group.generation_failed"> · {{num(group.generation_failed)}} {{label('GENERATION_FAILED')}}</template>
              <template v-if="!generating && group.minimum!=null"> · {{t('最低焓','Min H')}} {{fixed(group.minimum,6)}} eV/atom</template>
            </p>
          </div>
          <div v-if="!generating && !failureGroup" class="segmented wrap">
            <button :class="{chosen:chart==='table'}" :aria-pressed="chart==='table'" @click="chart='table'">{{t('候选列表','Candidates')}}</button>
            <button :class="{chosen:chart==='distribution'}" :aria-pressed="chart==='distribution'" @click="chart='distribution'"><Icon name="histogram" :size="15"/>{{t('焓分布','Histogram')}}</button>
            <button :class="{chosen:chart==='trend'}" :aria-pressed="chart==='trend'" @click="chart='trend'"><Icon name="trend" :size="15"/>{{t('最低焓','Minimum')}}</button>
            <button :class="{chosen:chart==='points'}" :aria-pressed="chart==='points'" @click="chart='points'"><Icon name="scatter" :size="15"/>{{t('本页候选','This page')}}</button>
          </div>
        </header>
        <div class="filters">
          <select v-model="view" :aria-label="t('候选状态','Candidate status')">
            <option v-for="k in views" :key="k" :value="k">{{label(k)}}</option>
          </select>
          <template v-if="view==='ranked'">
            <label class="inline">Top N<input type="number" min="1" max="100000" v-model.number="top" :placeholder="t('全部','All')"></label>
            <label class="inline">ΔH ≤ <input type="number" step="any" min="0" v-model.number="windowMeV" :placeholder="t('不限','Any')"> meV/atom</label>
          </template>
          <span class="grow"></span>
          <span v-if="results" class="muted">{{num(results.count)}} {{t('条结果','results')}}</span>
        </div>
        <p v-if="invalid" class="notice error inset">{{t('请检查数量与焓窗口。','Check the candidate count and enthalpy window.')}}</p>
        <template v-else-if="results">
        <div v-if="chart!=='table' && !generating && !failureGroup" class="result-chart">
          <div class="energy">
            <p class="plot-title">{{chart==='distribution'?t('已收敛结构数 / 每原子焓','Converged count vs. enthalpy'):t('每原子焓 / 尝试序号','Enthalpy vs. attempt')}} · eV/atom</p>
            <EnergyChart :results="results" :mode="chart" :selected="item?.id" @select="inspect"/>
          </div>
          <div class="preview">
            <div class="row"><b>{{item?.candidate||'—'}}</b><span class="grow"/><button class="icon" :disabled="!cell" :title="label('viewer')" @click="openViewer"><Icon name="expand"/></button></div>
            <Crystal v-if="cell" :cell="cell" compact :repeat="cell.elements.length<9?2:1"/>
            <div v-else class="empty">{{ t('没有可预览的结构','No preview available') }}</div>
          </div>
        </div>
        <p class="notice warn inset" v-if="results.insufficient">{{t('当前筛选条件下的收敛候选不足指定数量，已显示实际结果。','Fewer converged candidates than requested meet the filters.')}}</p>
        <div class="notice warn inset" v-if="(view==='ranked'||view==='GENERATED') && !results.count && (group.invalid || group.generation_failed)">
          <button class="link" @click="view=group.invalid?'INVALID':'GENERATION_FAILED'">
            {{t('查看失败候选和原因','Inspect failed candidates and reasons')}} <Icon name="arrow"/>
          </button>
        </div>
        <div class="notice warn inset" v-if="item?.reason">
          <div><b>{{item.candidate}}</b> · {{item.reason}}<br>{{hint(item.reason)}}</div>
        </div>
        <div class="table-scroll limited" ref="table" @scrollend="rememberScroll">
          <table><thead><tr><th></th><th>#</th><th>{{ t('候选结构','Candidate') }}</th><th>{{t('状态','Status')}}</th><th v-if="!generating">H (eV/atom)</th><th v-if="!generating">ΔH (meV/atom)</th><th>{{t('原子数','Atoms')}}</th><th></th></tr></thead>
            <tbody><tr v-for="(r,i) in results.rows" :key="r.id" :class="{selected:item?.id===r.id}" tabindex="0" @click="showCandidate(r)" @keydown.enter.self="showCandidate(r)">
              <td><input v-model="selected" :value="r.id" type="checkbox" :aria-label="r.candidate" @click.stop></td>
              <td>{{view==='ranked'?offset+i+1:r.attempt}}</td><td><b>{{r.candidate}}</b></td><td><Badge :state="r.status"/></td>
              <td class="wide-number" v-if="!generating">{{fixed(r.enthalpy,6)}}</td>
              <td class="wide-number" v-if="!generating">{{fixed(r.delta,3)}}</td>
              <td class="wide-number">{{num(r.atoms)}}</td>
              <td><button class="link" :disabled="!connected||!r.initial||r.status==='INVALID'" @click.stop="showCandidate(r);openViewer()">{{matched[r.id] || t('查看','View')}}</button></td>
              <td class="candidate-values">
                <span v-if="r.atoms!=null">{{num(r.atoms)}} {{t('个原子','atoms')}}</span>
                <span v-if="!generating && r.enthalpy!=null">H {{fixed(r.enthalpy,6)}} eV/atom</span>
                <span v-if="!generating && r.delta!=null">ΔH {{fixed(r.delta,3)}} meV/atom</span>
              </td>
            </tr></tbody>
          </table>
        </div>
        <div class="filters">
          <span>{{t('已选','Selected')}} {{selected.length}}</span>
          <button v-if="!demo && generating && selected.length && capabilities?.features?.includes('replay_selection')"
            class="button" @click="nextStage" :disabled="partial||busy||!connected||selected.length>1000">
            {{t('重放所选候选','Replay selection')}}
          </button>
          <template v-if="!demo && !generating && selected.length">
            <select v-model="reference">
              <option value="">{{ t('相似结构分组','Group duplicates') }}</option>
              <option v-for="r in capabilities?.references" :key="r" :value="r">{{r}} · CIF</option>
            </select>
            <button class="button" @click="compare" :disabled="partial||busy||!connected||selected.length>50">{{t('匹配','Match')}}</button>
            <button class="button" @click="nextStage" :disabled="partial||busy||!connected||selected.length>1000">{{t('下一阶段弛豫','Relax selection')}}</button>
          </template>
          <span class="grow"></span>
          <button class="button small" :disabled="offset===0" :aria-label="t('上一页','Previous page')" @click="changePage(Math.max(0,offset-100))"><Icon name="back"/></button>
          <small>{{Math.floor(offset/100)+1}} / {{Math.max(1,Math.ceil(results.count/100))}}</small>
          <button class="button small" :disabled="offset+100>=results.count" :aria-label="t('下一页','Next page')" @click="changePage(offset+100)"><Icon name="right"/></button>
        </div>
        </template>
      </section>
      <div v-else class="card empty">{{t('此任务暂无候选记录。','No indexed candidates for this task.')}}</div>
    </div>
  </template>
  <ElDialog v-model="exporting" :title="t('导出结果','Export results')" width="min(500px,94vw)" append-to-body>
    <div class="stack">
      <select v-model="scope">
        <option value="batch">{{current?.mode==='generate'?t('所有生成结构','All generated structures'):t('全部体系分别取低焓候选','Low-enthalpy candidates for each system')}}</option>
        <option value="selected" :disabled="!selected.length">{{t('仅选中候选','Selected candidates')}} · {{selected.length}}</option>
      </select>
      <p v-if="scope==='batch'&&current?.mode!=='generate'">Top {{top||t('全部','All')}} · ΔH ≤ {{windowMeV===''?'∞':windowMeV}} meV/atom</p>
      <div class="stack layout-choice">
        <b>{{t('目录组织','Directory layout')}}</b>
        <label class="inline"><input type="radio" name="layout" value="grouped" v-model="layout">{{t('按任务和组成分目录','Group by task and composition')}}</label>
        <label class="inline"><input type="radio" name="layout" value="flat" v-model="layout">{{t('平铺保存','Flat directory')}}</label>
      </div>
      <div class="row wrap">
        <label v-for="ext in ['csv','cell','res','cif']" :key="ext" class="inline">
          <input type="checkbox" v-model="formats" :value="ext" :disabled="ext==='csv'||demo">{{ext.toUpperCase()}}
        </label>
      </div>
      <small>{{demo?t('演示数据只导出标注的 CSV。','Demo exports a labelled CSV only.'):t('导出前核验原始文件，缺少的结构格式不会伪造。','Files are reverified. Only available structures are included.')}}</small>
      <button class="button primary" :disabled="busy" @click="save">{{busy?t('正在校验…','Verifying…'):t('下载 ZIP','Download ZIP')}}</button>
    </div>
  </ElDialog>
</template>
