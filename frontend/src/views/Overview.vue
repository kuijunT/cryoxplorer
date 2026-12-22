<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { api, query } from '../api'
import type { Candidate, Crystal as Geometry, Group, Results } from '../api/types'
import { openExperiment, connected, current, desktopSsh, experiments, go, refreshKey, report, totals } from '../stores/workspace'
import { label, num, fixed, t } from '../locales'
import Chart from '../components/Chart.vue'
import { chartColors } from '../components/chartColors'
import Crystal from '../components/Crystal.vue'
import EnergyChart from '../components/EnergyChart.vue'
import Icon from '../components/Icon.vue'
import RunTable from '../components/RunTable.vue'

const failures = computed(() => experiments.value.filter(row => row.state?.status === 'FAILED'))
const counts = computed(() => {
  const rows = experiments.value
  const count = (...states: string[]) => rows.filter(row => states.includes(row.state?.status ?? 'UNKNOWN')).length
  return [
    { icon: 'experiments', label: t('全部实验', 'Experiments'), n: rows.length },
    { icon: 'running', label: label('RUNNING'), n: count('RUNNING') },
    { icon: 'done', label: label('DONE'), n: count('DONE') },
    { icon: 'viewer', label: t('候选结构', 'Candidates'), n: rows.reduce((s, e) => s + totals(e).attempted, 0) },
  ]
})
const breakdown = computed(() => {
  const e = current.value
  const sums = e ? totals(e) : { attempted: 0, converged: 0, failed: 0 }
  const target = Math.max(e?.attempts || 0, sums.attempted)
  const colors = chartColors.value
  return [
    { name: label('CONVERGED'), value: sums.converged, color: colors.series },
    { name: label('GENERATED'), value: Math.max(0, sums.attempted - sums.converged - sums.failed), color: colors.generated },
    { name: t('未收敛或失败', 'Not converged / failed'), value: sums.failed, color: colors.failed },
    { name: t('剩余尝试', 'Remaining'), value: target - sums.attempted, color: colors.remaining },
  ].filter(item => item.value)
})
const ring = computed(() => ({
  series: [{
    type: 'pie', radius: ['73%', '95%'], label: { show: false }, padAngle: breakdown.value.length>1 ? 1.5 : 0,
    emphasis: { scaleSize: 3 },
    data: breakdown.value.map(d => ({ ...d, itemStyle: { color: d.color } }))
  }],
}))
const geometry = shallowRef<Geometry>()
const candidate = shallowRef<Candidate>()
const results = shallowRef<Results>()
const group = ref<Group>()
const mode = ref<'trend' | 'distribution'>('distribution')
let previous = ''
watch([() => current.value?.id, refreshKey, connected], async ([uid], _, onCleanup) => {
  let stale = false
  onCleanup(() => { stale = true })
  if (previous !== uid) {
    results.value = candidate.value = geometry.value = group.value = undefined
    previous = uid || ''
  }
  if (!uid) return
  try {
    const { groups } = await api<{ groups: Group[] }>(`/experiments/${uid}/summary`)
    if (stale) return
    const first = groups.find(g => g.converged) ?? groups[0]
    if (!first) {
      results.value = candidate.value = geometry.value = group.value = undefined
      return
    }
    const page = await api<Results>(`/experiments/${uid}/results` + query({
      task: first.task, composition: first.composition, view: first.converged ? 'ranked' : 'all',
    }))
    if (stale) return
    group.value = first
    results.value = page
    const item = page.rows.find(r => r.initial && r.status !== 'INVALID')
    if (desktopSsh.value && !connected.value && item && candidate.value?.id === item.id) return
    if (!connected.value || !item) {
      candidate.value = geometry.value = undefined
      return
    }
    if (candidate.value?.id === item.id && geometry.value) return
    geometry.value = undefined
    candidate.value = item
    const response = await api<Geometry>(`/candidates/${item.id}/structure`)
    if (!stale) geometry.value = response
  } catch (error) { if (!stale) report(error) }
}, { immediate: true })
const cell = computed(() => geometry.value?.relaxed || geometry.value?.initial)
function openViewer() {
  if (current.value) openExperiment(current.value.id, 'viewer', candidate.value?.id)
}
</script>
<template>
  <dl class="metrics">
    <div class="metric" v-for="item in counts" :key="item.icon">
      <dt><Icon :name="item.icon" :size="16"/>{{ item.label }}</dt>
      <dd>{{ num(item.n) }}</dd>
    </div>
  </dl>
  <div class="notice warn space" v-if="failures.length">
    <Icon name="alert"/>{{t('存在失败的实验','Failed experiments')}} · {{num(failures.length)}}
    <button class="link" @click="go('experiments',failures[0].id)">{{t('查看','Inspect')}}</button>
  </div>
  <div v-if="experiments.length" class="dashboard">
    <section class="card recent">
      <div class="card-head">
        <h2>{{ t('实验进度','Experiment progress') }}</h2>
        <button class="link" @click="go('experiments')">{{ t('查看全部','View all') }}<Icon name="right" :size="15"/></button>
      </div>
      <RunTable :items="experiments.slice(0,5)" mini/>
    </section>
    <section class="card preview">
      <div class="card-head">
        <h2>{{ t('结构预览','Structure preview') }}</h2>
        <span class="muted" :title="current?.name">{{ current?.name }}</span>
        <button class="icon" :title="label('viewer')" :disabled="!cell || !connected" @click="openViewer"><Icon name="expand" :size="17"/></button>
      </div>
      <template v-if="cell && candidate && (connected || desktopSsh)">
        <Crystal :cell="cell" :repeat="cell.elements.length<=10 ? 2:1" compact />
        <div class="preview-caption">
          <div><strong>{{ group?.composition }}</strong><small>{{ candidate.candidate }}</small></div>
          <div class="align-right"><b>{{ fixed(candidate.enthalpy,5) }}</b><small>eV/atom</small></div>
        </div>
      </template>
      <div v-else class="empty">{{ t('选择已连接且有候选的实验','Select a connected experiment with candidates') }}</div>
    </section>
    <section class="card energy">
      <div class="card-head">
        <div>
          <h2>{{ mode==='distribution' ? t('焓分布','Enthalpy distribution') : t('搜索进展','Search progress') }}</h2>
          <p class="plot-title" v-if="group">{{ group.composition }} · {{ t('已收敛候选','Converged candidates') }} · eV/atom</p>
        </div>
        <div class="segmented">
          <button @click="mode='distribution'" :aria-pressed="mode==='distribution'" :class="{chosen:mode==='distribution'}"><Icon name="histogram" :size="15"/>{{ t('分布','Histogram') }}</button>
          <button @click="mode='trend'" :aria-pressed="mode==='trend'" :class="{chosen:mode==='trend'}"><Icon name="trend" :size="15"/>{{ t('最低焓','Minimum') }}</button>
        </div>
      </div>
      <EnergyChart v-if="results" :results="results" :mode="mode" @select="go('analysis')"/>
      <div v-else class="empty">{{ t('等待计算结果','Waiting for results') }}</div>
    </section>
    <section class="card status-chart">
      <div class="card-head"><h2>{{ t('候选状态','Candidate status') }}</h2><span class="muted" :title="current?.name">{{ current?.name }}</span></div>
      <div class="distribution" v-if="current && breakdown.length">
        <div class="ring"><Chart :options="ring"/><div><b>{{ num(totals(current).attempted) }}</b><small>{{ t('已尝试','Attempts') }}</small></div></div>
        <div class="key">
          <div v-for="d in breakdown" :key="d.name"><i :style="{background:d.color}"></i>{{ d.name }}<b>{{ num(d.value) }}</b></div>
        </div>
      </div>
      <div v-else class="empty">—</div>
    </section>
  </div>
  <div v-else class="card empty">
    <Icon name="experiments" :size="40"/>
    {{ t('在当前环境新建实验，或登记已有计算目录。','Start an experiment or register an existing run.') }}
    <button class="link" @click="go('experiments')">{{ label('experiments') }}<Icon name="right"/></button>
  </div>
</template>
