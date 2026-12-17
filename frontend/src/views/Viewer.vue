<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { ElSwitch } from 'element-plus'
import { api, query } from '../api'
import type { Candidate, Cell, Crystal as Geometry, Group, Results } from '../api/types'
import { candidateId, connected, current, go, report } from '../stores/workspace'
import { fixed, t, label } from '../locales'
import Crystal from '../components/Crystal.vue'
import Trajectory from '../components/Trajectory.vue'

const rows = shallowRef<Candidate[]>([])
const repeat = ref(1)
const box = ref(true)
const crystal = shallowRef<Geometry>()
const frame = ref<number | null>(null)
const item = computed(() => rows.value.find(r => r.id === candidateId.value))
const cells = computed(() => [
  { title: frame.value === null ? t('初始结构', 'Initial structure') : t('轨迹帧', 'Frame') + ' ' + frame.value, cell: crystal.value?.initial },
  { title: t('弛豫后结构', 'Relaxed structure'), cell: crystal.value?.relaxed },
].filter((x): x is { title: string; cell: Cell } => !!x.cell))
const length = (v: number[]) => Math.hypot(...v)
const angle = (v: number[], w: number[]) => Math.acos(Math.max(-1, Math.min(1,
  v.reduce((s, value, k) => s + value * w[k], 0) / (length(v) * length(w))))) * 180 / Math.PI
watch(() => current.value?.id, async (uid, _, cleanup) => {
  let stale = false
  cleanup(() => { stale = true })
  frame.value = null
  rows.value = []
  if (!uid) return
  try {
    const { groups } = await api<{ groups: Group[] }>(`/experiments/${uid}/summary`)
    const source = candidateId.value ? await api<Candidate>(`/candidates/${candidateId.value}`) : undefined
    if (stale) return
    const chosen = source?.experiment === uid ? source : undefined
    const g = groups.find(group => group.task === chosen?.task && group.composition === chosen?.composition)
      || groups.find(group => group.converged > 0) || groups[0]
    if (!g || stale) return
    const result = await api<Results>(`/experiments/${uid}/results` + query({
      task: g.task, composition: g.composition, view: g.converged ? 'ranked' : 'all',
    }))
    if (stale) return
    rows.value = result.rows.filter(r => r.initial && r.status !== 'INVALID')
    if (chosen && !rows.value.some(r => r.id === chosen.id)) rows.value = [chosen, ...rows.value]
    if (!chosen) candidateId.value = rows.value[0]?.id || ''
  } catch (error) { if (!stale) report(error) }
}, { immediate: true })
watch([candidateId, frame, connected], async ([cid, n], _, cleanup) => {
  let stale = false
  cleanup(() => { stale = true })
  crystal.value = undefined
  if (!cid || !connected.value) return
  try {
    const response = await api<Geometry>(`/candidates/${cid}/structure` + query({ frame: n }))
    if (!stale) crystal.value = response
  } catch (error) { if (!stale) report(error) }
}, { immediate: true })
</script>
<template>
  <section class="card filters space">
    <select :value="candidateId" :aria-label="t('候选结构','Candidate')" @change="frame=null;candidateId=($event.target as HTMLSelectElement).value">
      <option v-if="!item && candidateId" :value="candidateId">{{t('分析页选中结构','Selected in Analysis')}}</option>
      <option v-for="r in rows" :key="r.id" :value="r.id">{{ r.candidate }} · {{fixed(r.enthalpy,5)}}</option>
    </select>
    <button class="link" @click="go('analysis')">{{label('analysis')}}</button>
    <span class="grow"></span>
    <label class="inline" @keydown.space.prevent="box=!box">{{t('晶胞','Unit cell')}}<ElSwitch v-model="box"/></label>
    <select v-model.number="repeat" :aria-label="t('扩胞','Repeat')">
      <option v-for="n in [1,2,3,4]" :value="n" :key="n">{{n}} × {{n}} × {{n}}</option>
    </select>
  </section>
  <Trajectory v-if="item?.trajectory" :candidate="item.id" v-model="frame"/>
  <div v-if="cells.length" class="viewer-grid space">
    <section v-for="entry in cells" :key="entry.title" class="card">
      <div class="card-head"><h2>{{entry.title}}</h2><span>{{entry.cell.elements.length}} {{t('个原子','atoms')}} · {{fixed(entry.cell.volume,3)}} Å³</span></div>
      <Crystal :cell="entry.cell" :repeat="repeat" :box="box"/>
      <div class="padded">
        <dl class="cell-values">
          <div v-for="(v,i) in entry.cell.lattice" :key="i"><dt>{{'abc'[i]}}</dt><dd>{{fixed(length(v),4)}} Å</dd></div>
          <div v-for="(_,i) in entry.cell.lattice" :key="i+3"><dt>{{'αβγ'[i]}}</dt>
            <dd>{{fixed(angle(entry.cell.lattice[(i+1)%3],entry.cell.lattice[(i+2)%3]),2)}}°</dd>
          </div>
        </dl>
        <details class="space"><summary>{{t('晶胞分数坐标','Fractional coordinates')}}</summary>
          <pre class="code">{{ entry.cell.positions.map((p,i)=>entry.cell.elements[i]+'   '+p.map(x=>fixed(x,7)).join('   ')).join('\n') }}</pre>
        </details>
      </div>
    </section>
  </div>
  <div v-else class="card empty space">{{ t('请在连接状态下从分析页选择可用结构。','Connect and select a viewable structure in Analysis.') }}</div>
  <p class="space muted">{{t('拖动或用方向键旋转，滚轮或加减键缩放，按 0 复位。扩胞仅影响显示，参数对应原始晶胞。','Drag or use arrow keys to rotate. Scroll or press + or − to zoom, 0 to reset. Values refer to the original cell.')}}</p>
</template>
