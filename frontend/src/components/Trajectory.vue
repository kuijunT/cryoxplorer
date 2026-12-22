<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { api } from '../api'
import { connected, report } from '../stores/workspace'
import { fixed, t } from '../locales'
import Chart from './Chart.vue'
import { chartColors } from './chartColors'

type Point = { energy: number | null; fmax: number | null; volume: number }
type Series = { points: Point[]; truncated: boolean }
const props = defineProps<{ candidate: string }>()
const frame = defineModel<number | null>({ required: true })
const series = shallowRef<Series>()
const busy = ref(false)
const metric = defineModel<keyof Point>('metric', { required: true })
const labels = computed(() => ({
  energy: t('势能', 'Potential energy') + ' (eV/atom)',
  fmax: t('最大原子受力', 'Max atomic force') + ' (eV/Å)',
  volume: t('体积', 'Volume') + ' (Å³)',
}))
const options = computed(() => ({
  grid: { top: 15, bottom: 30, left: 24, right: 70, containLabel: true },
  xAxis: { type: 'value', name: t('帧', 'Frame'), minInterval: 1, splitLine: { show: false },
    axisLabel: { color: chartColors.value.muted }, nameTextStyle: { color: chartColors.value.muted } },
  yAxis: { type: 'value', scale: true, axisLabel: { color: chartColors.value.muted },
    splitLine: { lineStyle: { color: chartColors.value.grid, type: 'dashed' } } },
  series: [{
    type: 'line', name: labels.value[metric.value],
    symbol: 'circle', symbolSize: 6, itemStyle: { color: chartColors.value.series },
    data: series.value?.points.map((point, i) => ({
      value: [i, point[metric.value]],
      ...(i === frame.value ? { symbolSize: 12, itemStyle: { color: chartColors.value.selection } } : {}),
    })),
  }],
}))
const point = computed(() => frame.value === null ? null : series.value?.points[frame.value])
const available = (field: keyof Point) => series.value?.points.some(p => p[field] !== null)
let serial = 0
onBeforeUnmount(() => { serial++ })
watch([() => props.candidate, connected], ([candidate, online], previous) => {
  serial++
  busy.value = false
  if (candidate !== previous[0]) series.value = undefined
  if (online && frame.value !== null && !series.value) void start(frame.value)
}, { immediate: true })
async function start(index = 0) {
  const request = ++serial
  busy.value = true
  try {
    const data = series.value || await api<Series>(`/candidates/${props.candidate}/trajectory`)
    if (request !== serial) return
    if (!data.points[index]) {
      frame.value = null
      throw new Error(t('原轨迹帧已不可用，已返回结构对比。','The saved frame is unavailable. Showing structure comparison.'))
    }
    series.value = data
    if (!available(metric.value)) metric.value = available('fmax') ? 'fmax' : 'volume'
    frame.value = index
  } catch (error) {
    if (request === serial) report(error)
  } finally {
    if (request === serial) busy.value = false
  }
}
</script>

<template>
  <section class="card space">
    <div class="filters">
      <button class="button" :disabled="frame===null" @click="frame=null">{{ t('结构对比','Compare') }}</button>
      <button class="button" :disabled="busy || !connected || frame!==null" @click="start()">{{ t('弛豫轨迹','Trajectory') }}</button>
      <template v-if="series && frame!==null">
        <button class="button" :disabled="frame===0" @click="frame--">−</button>
        <input type="range" min="0" :max="series.points.length-1" step="1" v-model.number="frame" :aria-label="t('轨迹帧','Frame')">
        <button class="button" :disabled="frame>=series.points.length-1" @click="frame++">+</button>
        <span>{{frame}} / {{series.points.length-1}}</span>
        <span class="grow"></span>
        <select v-model="metric" :aria-label="t('轨迹指标','Property')">
          <option v-for="(label,key) in labels" :key="key" :value="key" :disabled="!available(key)">{{label}}</option>
        </select>
        <b v-if="point">{{fixed(point[metric],6)}}</b>
      </template>
    </div>
    <template v-if="series && frame!==null">
      <Chart :options="options" @select="frame=$event"/>
      <p class="inset muted">{{t('帧从 0 开始，仅显示已记录的物理量。势能与用于排名的焓分开显示。','Frames start at 0. Only saved quantities are shown. Potential energy is separate from the enthalpy used for ranking.')}}</p>
      <p class="inset notice warn" v-if="series.truncated">{{t('仅显示前 5,000 帧。','Only the first 5,000 frames are shown.')}}</p>
    </template>
  </section>
</template>
