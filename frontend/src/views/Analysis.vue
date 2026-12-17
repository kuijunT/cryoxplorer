<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { ElDialog } from 'element-plus'
import type { Candidate, Crystal as Geometry, Group, Results } from '../api/types'
import { api, exportResults, query } from '../api'
import { capabilities, candidateId, connected, create, current, demo, go, refreshKey, report } from '../stores/workspace'
import { fixed, hint, label, num, t } from '../locales'
import Icon from '../components/Icon.vue'
import Crystal from '../components/Crystal.vue'
import EnergyChart from '../components/EnergyChart.vue'
import Badge from '../components/Badge.vue'

const groups = shallowRef<Group[]>([])
const key = (g: Group) => g.task + ' / ' + g.composition
const groupId = ref('')
const group = computed(() => groups.value.find(g => key(g) === groupId.value) ?? groups.value[0])
const search = ref('')
const view = ref('ranked')
const top = ref<number | ''>(10)
const windowMeV = ref<number | ''>('')
const offset = ref(0)
const results = shallowRef<Results>()
const chart = ref<'points' | 'distribution' | 'trend'>('points')
const item = shallowRef<Candidate>()
const geometry = shallowRef<Geometry>()
const cell = computed(() => geometry.value?.relaxed || geometry.value?.initial)
const selected = ref<string[]>([])
const taskSearch = computed(() => groups.value.filter(g => key(g).toLowerCase().includes(search.value.toLowerCase())))
const exporting = ref(false)
const formats = ref(['csv'])
const busy = ref(false)
const reference = ref('')
const matched = ref<Record<string, string>>({})
const scope = ref<'selected' | 'batch'>('batch')
const partial = ref(false)

let prior = ''
watch([() => current.value?.id, refreshKey], async ([uid], _, onCleanup) => {
  let stale = false
  onCleanup(() => { stale = true })
  if (prior !== uid) {
    prior = uid || ''
    groupId.value = search.value = ''
    groups.value = []
    view.value = current.value?.mode === 'generate' ? 'GENERATED' : 'ranked'
    chart.value = 'points'
  }
  if (!uid) return
  try {
    const summary = await api<{ groups: Group[]; incomplete: boolean }>(`/experiments/${uid}/summary`)
    if (stale) return
    groups.value = summary.groups
    partial.value = summary.incomplete
    if (!groupId.value && summary.groups[0]) groupId.value = key(summary.groups[0])
  } catch (error) { if (!stale) report(error) }
}, { immediate: true })
watch([groupId, view, top, windowMeV], () => {
  offset.value = 0
  selected.value = []
  matched.value = {}
  item.value = undefined
})
watch([group, view, top, windowMeV, offset], async (_, __, onCleanup) => {
  let stale = false
  onCleanup(() => { stale = true })
  const g = group.value
  if (!g || !current.value) { results.value = item.value = undefined; return }
  if (top.value !== '' && (!Number.isInteger(top.value) || top.value < 1)) return
  if (windowMeV.value !== '' && windowMeV.value < 0) return
  try {
    const page = await api<Results>(`/experiments/${current.value.id}/results` + query({
      task: g.task, composition: g.composition, view: view.value, top_n: top.value || 0,
      window: windowMeV.value, offset: offset.value,
    }))
    if (stale) return
    results.value = page
    item.value = page.rows.find(r => r.id === item.value?.id) ?? page.rows[0]
  } catch (error) { if (!stale) report(error) }
}, { immediate: true })
watch([() => item.value?.id, connected], async ([cid], _, onCleanup) => {
  let stale = false
  onCleanup(() => { stale = true })
  geometry.value = undefined
  if (!cid || !connected.value || !item.value?.initial || item.value.status === 'INVALID') return
  try {
    const data = await api<Geometry>(`/candidates/${cid}/structure`)
    if (!stale) geometry.value = data
  } catch (error) { if (!stale) report(error) }
})
function inspect(index: number) {
  if (chart.value === 'points' && results.value) item.value = results.value.rows[index]
}
function openViewer() {
  candidateId.value = item.value?.id || ''
  go('viewer')
}
function openExport() {
  scope.value = selected.value.length ? 'selected' : 'batch'
  formats.value = demo.value ? ['csv'] : ['csv', 'cell', 'res', 'cif']
  exporting.value = true
}
async function save() {
  if (!current.value) return
  busy.value = true
  try {
    await exportResults(current.value.id, {
      formats: formats.value, ids: scope.value === 'selected' ? selected.value : [],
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
  if (!source || busy.value || !confirm(t('将选中的收敛结构保存为新的弛豫输入？原结果保留。', 'Save selected converged structures as input for another relaxation? The source stays unchanged.'))) return
  busy.value = true
  try {
    const result = await api<{ stage: string; replay: string; formula: string; count: number }>(
      `/experiments/${source.id}/stage`, { ids: selected.value })
    if (current.value?.id !== source.id) return
    create({
      name: source.name, formulas: [result.formula], stage: result.stage, replay: result.replay,
      workers: source.settings?.workers || 1, slurm: source.settings?.slurm,
      options: { ...source.settings?.options, num_structures: result.count },
      relaxation: source.settings?.relaxation || { backend: source.backend || 'symmetrix' },
    })
  } catch (error) { report(error) }
  finally { busy.value = false }
}
</script>
<template>
  <template v-if="current">
    <div class="notice warn space" v-if="partial">{{t('索引尚未同步完毕，排名为当前快照。','Indexing is incomplete. Rankings reflect a partial snapshot.')}}</div>
    <section class="card space">
      <div class="card-head wrap">
        <h2>{{ t('体系汇总','System summary') }} <span class="muted">· {{groups.length}}</span></h2>
        <label class="input-icon"><Icon name="search"/><input v-model="search" :placeholder="t('查找体系','Find a system')"></label>
        <button class="button primary" :disabled="!connected||partial||!groups.length" @click="openExport"><Icon name="download"/>{{ t('导出结果','Export results') }}</button>
      </div>
      <div class="table-scroll group-table"><table>
        <thead><tr><th>{{t('体系 / 实际组成','Task / composition')}}</th><th>{{t('尝试','Attempts')}}</th><th>{{label('GENERATED')}}</th>
          <th>{{t('收敛率','Convergence')}}</th><th>{{label('CONVERGED')}}</th><th>{{label('NONCONVERGED')}}</th>
          <th>{{label('INVALID')}}</th><th>{{label('GENERATION_FAILED')}}</th><th>{{ t('最低焓','Min. H') }} (eV/atom)</th></tr></thead>
        <tbody>
          <tr v-for="g in taskSearch" :key="key(g)" :class="{selected:groupId===key(g)}" tabindex="0" @click="groupId=key(g)" @keydown.enter="groupId=key(g)">
            <td><strong>{{g.task===g.composition?g.task:key(g)}}</strong></td><td>{{num(g.attempted)}}</td>
            <td>{{num(g.generated)}}</td><td>{{current.mode==='generate'?'—':fixed(g.converged*100/g.attempted,1)+'%'}}</td>
            <td>{{num(g.converged)}}</td><td>{{num(g.nonconverged)}}</td><td>{{num(g.invalid)}}</td><td>{{num(g.generation_failed)}}</td>
            <td>{{fixed(g.minimum,6)}}</td>
          </tr>
        </tbody>
      </table></div>
      <div class="empty" v-if="!taskSearch.length">{{ t('未找到已登记的候选','No indexed candidates found') }}</div>
    </section>
    <template v-if="group && results">
      <div class="dashboard space">
        <section class="card energy">
          <div class="card-head wrap">
            <div>
              <h2>{{group.composition}} · eV/atom</h2>
              <p class="plot-title">{{chart==='distribution'?t('已收敛结构数 / 每原子焓','Converged count vs. enthalpy'):t('每原子焓 / 尝试序号','Enthalpy vs. attempt')}}</p>
            </div>
            <div class="segmented">
              <button :class="{chosen:chart==='points'}" :aria-pressed="chart==='points'" @click="chart='points'"><Icon name="scatter" :size="15"/>{{t('本页候选','This page')}}</button>
              <button :class="{chosen:chart==='distribution'}" :aria-pressed="chart==='distribution'" @click="chart='distribution'"><Icon name="histogram" :size="15"/>{{t('分布','Histogram')}}</button>
              <button :class="{chosen:chart==='trend'}" :aria-pressed="chart==='trend'" @click="chart='trend'"><Icon name="trend" :size="15"/>{{t('最低焓','Minimum')}}</button>
            </div>
          </div>
          <EnergyChart :results="results" :mode="chart" :selected="item?.id" @select="inspect"/>
        </section>
        <section class="card preview">
          <div class="card-head"><h2>{{item?.candidate||'—'}}</h2>
            <button class="icon" :disabled="!cell" :title="label('viewer')" @click="openViewer"><Icon name="expand"/></button>
          </div>
          <Crystal v-if="cell" :cell="cell" compact :repeat="cell.elements.length<9?2:1"/>
          <div v-else class="empty">{{ t('没有可预览的结构','No preview available') }}</div>
        </section>
      </div>
      <section class="card space">
        <div class="filters">
          <select v-model="view" :aria-label="t('候选状态','Candidate status')">
            <option v-for="k in ['ranked','all','CONVERGED','NONCONVERGED','GENERATED','INVALID','GENERATION_FAILED']" :key="k" :value="k">{{label(k)}}</option>
          </select>
          <template v-if="view==='ranked'">
            <label class="inline">Top N<input type="number" min="1" max="100000" v-model.number="top" :placeholder="t('全部','All')"></label>
            <label class="inline">ΔH ≤ <input type="number" step="any" min="0" v-model.number="windowMeV" :placeholder="t('不限','Any')"> meV/atom</label>
          </template>
          <span class="grow"></span>
          <span class="muted">{{num(results.count)}} {{t('条结果','results')}}</span>
        </div>
        <p class="notice warn inset" v-if="results.insufficient">{{t('当前筛选条件下的收敛候选不足指定数量，已显示实际结果。','Fewer converged candidates than requested meet the filters.')}}</p>
        <div class="notice warn inset" v-if="view==='ranked' && !results.count && (group.invalid || group.generation_failed)">
          <button class="link" @click="view=group.invalid?'INVALID':'GENERATION_FAILED'">
            {{t('查看失败候选和原因','Inspect failed candidates and reasons')}} <Icon name="arrow"/>
          </button>
        </div>
        <div class="notice warn inset" v-if="item?.reason">
          <div><b>{{item.candidate}}</b> · {{item.reason}}<br>{{hint(item.reason)}}</div>
        </div>
        <div class="table-scroll limited">
          <table><thead><tr><th></th><th>#</th><th>{{ t('候选结构','Candidate') }}</th><th>{{t('状态','Status')}}</th><th>H (eV/atom)</th><th>ΔH (meV/atom)</th><th>{{t('原子数','Atoms')}}</th><th></th></tr></thead>
            <tbody><tr v-for="(r,i) in results.rows" :key="r.id" :class="{selected:item?.id===r.id}" tabindex="0" @click="item=r" @keydown.enter.self="item=r">
              <td><input v-model="selected" :value="r.id" type="checkbox" :aria-label="r.candidate" @click.stop></td>
              <td>{{view==='ranked'?offset+i+1:r.attempt}}</td><td><b>{{r.candidate}}</b></td><td><Badge :state="r.status"/></td>
              <td>{{fixed(r.enthalpy,6)}}</td><td>{{fixed(r.delta,3)}}</td><td>{{num(r.atoms)}}</td>
              <td><button class="link" :disabled="!connected||!r.initial||r.status==='INVALID'" @click.stop="item=r;openViewer()">{{matched[r.id] || t('查看','View')}}</button></td>
            </tr></tbody>
          </table>
        </div>
        <div class="filters">
          <span>{{t('已选','Selected')}} {{selected.length}}</span>
          <template v-if="!demo && selected.length">
            <select v-model="reference">
              <option value="">{{ t('相似结构分组','Group duplicates') }}</option>
              <option v-for="r in capabilities?.references" :key="r" :value="r">{{r}} · CIF</option>
            </select>
            <button class="button" @click="compare" :disabled="partial||busy||!connected||selected.length>50">{{t('匹配','Match')}}</button>
            <button class="button" @click="nextStage" :disabled="partial||busy||!connected||selected.length>1000">{{t('下一阶段弛豫','Relax selection')}}</button>
          </template>
          <span class="grow"></span>
          <button class="button small" :disabled="offset===0" :aria-label="t('上一页','Previous page')" @click="offset-=100"><Icon name="back"/></button>
          <small>{{Math.floor(offset/100)+1}} / {{Math.max(1,Math.ceil(results.count/100))}}</small>
          <button class="button small" :disabled="offset+100>=results.count" :aria-label="t('下一页','Next page')" @click="offset+=100"><Icon name="right"/></button>
        </div>
      </section>
    </template>
  </template>
  <ElDialog v-model="exporting" :title="t('导出结果','Export results')" width="min(500px,94vw)" append-to-body>
    <div class="stack">
      <select v-model="scope">
        <option value="batch">{{current?.mode==='generate'?t('所有生成结构','All generated structures'):t('全部体系分别取低焓候选','Low-enthalpy candidates for each system')}}</option>
        <option value="selected" :disabled="!selected.length">{{t('仅选中候选','Selected candidates')}} · {{selected.length}}</option>
      </select>
      <p v-if="scope==='batch'&&current?.mode!=='generate'">Top {{top||t('全部','All')}} · ΔH ≤ {{windowMeV===''?'∞':windowMeV}} meV/atom</p>
      <div class="row">
        <label v-for="ext in ['csv','cell','res','cif']" :key="ext" class="inline">
          <input type="checkbox" v-model="formats" :value="ext" :disabled="ext==='csv'||demo">{{ext.toUpperCase()}}
        </label>
      </div>
      <small>{{demo?t('演示数据只导出标注的 CSV。','Demo exports a labelled CSV only.'):t('导出前核验原始文件，缺少的结构格式不会伪造。','Files are reverified. Only available structures are included.')}}</small>
      <button class="button primary" :disabled="busy" @click="save">{{busy?t('正在校验…','Verifying…'):t('下载 ZIP','Download ZIP')}}</button>
    </div>
  </ElDialog>
</template>
