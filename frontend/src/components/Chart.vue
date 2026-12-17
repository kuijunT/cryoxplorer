<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { init, use, type EChartsType, type EChartsCoreOption } from 'echarts/core'
import { BarChart, LineChart, PieChart, ScatterChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { chartColors } from './chartColors'
use([BarChart, LineChart, PieChart, ScatterChart, GridComponent, TooltipComponent, CanvasRenderer])
const props = defineProps<{ options: EChartsCoreOption }>()
const emit = defineEmits<{ select: [index: number] }>()
const container = ref<HTMLDivElement>()
let graph: EChartsType | undefined
let observer: ResizeObserver
function draw() {
  const fontFamily = getComputedStyle(container.value!).fontFamily
  graph?.setOption({
    animation: false,
    textStyle: { fontFamily, fontSize: 12, color: chartColors.value.muted },
    tooltip: {
      trigger: 'item', renderMode: 'richText', confine: true,
      backgroundColor: chartColors.value.surface, borderColor: chartColors.value.grid, borderWidth: 1, padding: 10,
      textStyle: { fontFamily, color: chartColors.value.text, fontSize: 12 },
    },
    ...props.options,
  }, true)
}
onMounted(() => {
  graph = init(container.value!)
  graph.on('click', data => emit('select', data.dataIndex))
  draw()
  observer = new ResizeObserver(() => graph?.resize())
  observer.observe(container.value!)
})
watch(() => props.options, draw)
onBeforeUnmount(() => { observer?.disconnect(); graph?.dispose() })
</script>
<template><div class="plot" ref="container"></div></template>
