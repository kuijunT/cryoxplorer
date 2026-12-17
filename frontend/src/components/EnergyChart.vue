<script setup lang="ts">
import { computed } from 'vue'
import type { Results } from '../api/types'
import Chart from './Chart.vue'
import { chartColors } from './chartColors'
import { t } from '../locales'
const props = defineProps<{ results: Results; mode: 'distribution' | 'trend' | 'points'; selected?: string }>()
const emit = defineEmits<{ select: [i: number] }>()
const options = computed(() => {
  const colors = chartColors.value
  const axis = { axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: colors.muted, margin: 10, fontSize: 11 } }
  const lines = { lineStyle: { color: colors.grid, type: 'dashed' } }
  const results = props.results
  const bars = props.mode === 'distribution'
  const points = props.mode === 'points'
  let lowest = Infinity
  return {
    grid: { left: 10, right: 16, top: 12, bottom: 6, containLabel: true },
    xAxis: {
      ...axis, type: bars ? 'category' : 'value', splitLine: { show: false }, scale: true,
      data: bars ? results.bins.map(b => b.low.toFixed(3) + ' – ' + b.high.toFixed(3)) : undefined,
      axisLabel: {
        ...axis.axisLabel, hideOverlap: true, interval: Math.max(0, Math.ceil(results.bins.length / 6) - 1),
        formatter: (v: string) => bars ? v.split(' – ')[0] : v
      },
    },
    yAxis: { ...axis, type: 'value', splitLine: lines, scale: !bars, splitNumber: 4 },
    series: [bars ? {
      type: 'bar', name: t('候选数量', 'Candidates'), barMaxWidth: 38, barCategoryGap: '17%',
      data: results.bins.map(b => b.count), itemStyle: { borderRadius: [2, 2, 0, 0], color: colors.bar },
      emphasis: { itemStyle: { color: colors.emphasis } },
    } : points ? {
      type: 'scatter', name: t('尝试序号 / 每原子焓', 'Attempt / enthalpy'),
      data: results.rows.map(row => ({
        value: [row.attempt, row.enthalpy], name: row.candidate,
        symbolSize: row.id === props.selected ? 13 : 8,
        itemStyle: { color: row.id === props.selected ? colors.selection : colors.series, opacity: .95 }
      })),
    } : {
      type: 'line', name: t('最低每原子焓', 'Minimum enthalpy'), step: 'end', showSymbol: false,
      data: results.trend.map(([n, h]) => [n, lowest = Math.min(lowest, h)]),
      lineStyle: { width: 2, color: colors.series }, areaStyle: { color: colors.area }, itemStyle: { color: colors.series },
    }],
  }
})
</script>
<template>
  <Chart v-if="results.converged" :options="options" @select="emit('select',$event)"/>
  <div v-else class="empty">{{ t('暂无已验证的收敛候选','No verified converged candidates') }}</div>
</template>
