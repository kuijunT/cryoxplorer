<script setup lang="ts">
import { computed } from 'vue'
import type { UsagePoint, UsageReport } from '../api/types'
import { chartColors } from './chartColors'
import Chart from './Chart.vue'
import { stamp, value } from './measurements'
import { t } from '../locales'

const props = defineProps<{ metric: keyof UsagePoint; label: string; series: UsageReport['series']; loading: boolean }>()
const options = computed(() => {
  const color = chartColors.value
  const gpu = props.metric === 'sm' || props.metric === 'vram'
  const memory = props.metric === 'rss' || props.metric === 'vram'
  const unit = memory ? ' GiB' : props.metric === 'sm' ? '%' : t(' 核',' cores')
  const data = props.series.map(p => {
    const n = p[props.metric]
    return [p.time * 1000, n == null ? null : n / (memory ? 2**30 : 1)]
  })
  const wide = (props.series.at(-1)?.time ?? 0) - (props.series[0]?.time ?? 0) > 86400
  const seriesColor = gpu ? color.generated : color.series
  return {
    grid: { left: 12, top: 12, right: 26, bottom: 8, containLabel: true },
    tooltip: {
      trigger: 'axis', renderMode: 'richText', confine: true, backgroundColor: color.surface, borderColor: color.grid,
      textStyle: { color: color.text, fontSize: 12 },
      formatter: (rows: { data: [number, number|null] }[]) => {
        if (!rows?.length) return ''
        const [time, n] = rows[0].data
        return stamp(time / 1000) + '\n' + props.label + '   ' + value(n, unit, 3)
      },
    },
    xAxis: {
      type: 'time', splitNumber: 4, axisTick: {show:false}, axisLine: {lineStyle:{color:color.grid}},
      axisLabel: { color:color.muted, hideOverlap:true, fontSize:11, formatter: wide ? '{MM}-{dd}' : '{HH}:{mm}:{ss}' },
    },
    yAxis: {
      type:'value', min:0, max: props.metric==='sm' ? 100 : undefined, splitNumber:props.metric==='sm' ? 4 : 3,
      axisLabel: {color:color.muted, fontSize:11}, splitLine:{lineStyle:{color:color.grid, type:'dashed'}},
    },
    series: [{
      type:'line', data, showSymbol:data.filter(row=>row[1]!=null).length<8, symbol:'circle', symbolSize:5,
      connectNulls:false, itemStyle:{color:seriesColor}, lineStyle:{width:1.7}, areaStyle:{opacity:0.07},
    }],
  }
})
</script>
<template>
  <article class="resource-plot">
    <h3>{{label}}</h3>
    <Chart v-if="series.some(row=>row[metric]!=null)" :options="options"/>
    <div class="plot missing-plot" v-else>{{loading?t('正在读取采样…','Loading samples…'):t('该时段暂无可用样本','No samples in this interval')}}</div>
  </article>
</template>
