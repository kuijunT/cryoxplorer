<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import type { ColorSpec, GLViewer } from '3dmol'
import type { Cell } from '../api/types'
import { t } from '../locales'
import { color, supercell } from './lattice'
import Icon from './Icon.vue'

const props = withDefaults(defineProps<{ cell: Cell; repeat?: number; box?: boolean; compact?: boolean }>(), { repeat: 1, box: true })
const container = ref<HTMLDivElement>()
const failed = ref(false)
const jmol = shallowRef<Record<string, ColorSpec>>({})
const symbols = computed(() => Array.from(new Set(props.cell.elements)))
let viewer: GLViewer | undefined
let observer: ResizeObserver | undefined
function zoom(factor: number) {
  viewer?.zoom(factor).render()
}
function move(event: KeyboardEvent) {
  if (event.ctrlKey || event.metaKey || event.altKey || !viewer) return
  switch (event.key) {
    case '+': case '=': zoom(1.18); break
    case '-': zoom(1/1.18); break
    case 'ArrowLeft': viewer.rotate(-10, 'y').render(); break
    case 'ArrowRight': viewer.rotate(10, 'y').render(); break
    case 'ArrowUp': viewer.rotate(-10, 'x').render(); break
    case 'ArrowDown': viewer.rotate(10, 'x').render(); break
    case '0': reset(); break
    default: return
  }
  event.preventDefault()
}
function reset() {
  if (!viewer) return
  const q = viewer.getView()
  viewer.setView([...q.slice(0, 4), 0, 0, 0, 1])
  viewer.setProjection('orthographic')
  // Keep the principal axes apart in projection for common cubic structures.
  viewer.rotate(20, 'x').rotate(-37, 'y').zoomTo().zoom(props.compact ? 1.39 : 1.45).render()
}
function draw() {
  if (!viewer) return
  const { atoms, edges } = supercell(props.cell, props.repeat)
  viewer.removeAllModels()
  viewer.removeAllShapes()
  const model = viewer.addModel()
  model.addAtoms(atoms)
  const radius = Math.cbrt(props.cell.volume / props.cell.elements.length) * .245
  for (const elem of symbols.value) {
    const scale = elem === 'O' ? .73 : elem === 'H' ? .55 : 1
    model.setStyle({ elem }, { sphere: { radius: radius * scale, color: color(elem, jmol.value) } })
  }
  if (props.box) for (const edge of edges) {
    viewer.addCylinder({ ...edge, color: '#8590a6', radius: radius * .048 })
  }
  viewer.render()
  reset()
}
onMounted(async () => {
  try {
    const { createViewer, elementColors } = await import('3dmol')
    if (!container.value) return
    jmol.value = elementColors.Jmol
    // A single-cell grid gives each panel its own WebGL context. A shared offscreen
    // context can retain deleted buffers when the other panel changes structures.
    viewer = createViewer(container.value, {
      backgroundColor: '#f7f8fb', backgroundAlpha: 0, antialias: true,
      rows: 1, cols: 1, row: 0, col: 0,
    })
    draw()
    observer = new ResizeObserver(() => viewer?.resize())
    observer.observe(container.value)
  } catch (error) {
    failed.value = true
    console.warn('Crystal renderer:', error)
  }
})
watch(() => [props.cell, props.box, props.repeat], draw)
onBeforeUnmount(() => {
  observer?.disconnect()
  const canvas = container.value?.querySelector('canvas')
  viewer?.destroy()
  viewer = undefined
  canvas?.getContext('webgl2')?.getExtension('WEBGL_lose_context')?.loseContext()
})
</script>

<template>
  <div class="crystal" :class="{compact}">
    <div class="canvas" ref="container" tabindex="0" @keydown="move" role="group"
      :aria-label="t('三维晶体，拖动或方向键旋转，滚轮或加减键缩放，0 重置。', '3D crystal. Drag or use arrow keys to rotate, scroll or use + and − to zoom, 0 to reset.')"></div>
    <template v-if="!failed">
      <span class="repeat-readout" v-if="compact">{{ repeat }} × {{ repeat }} × {{ repeat }}</span>
      <div class="cell-legend"><span v-for="elem in symbols" :key="elem"><i :style="{background: color(elem, jmol)}"></i>{{ elem }}</span></div>
      <div class="view-controls">
        <button class="icon" :title="t('缩小','Zoom out')" @click="zoom(1/1.18)"><Icon name="minus" :size="15"/></button>
        <button class="icon" :title="t('放大','Zoom in')" @click="zoom(1.18)"><Icon name="plus" :size="15"/></button>
        <button class="icon reset" :title="t('重置视角','Reset view')" @click="reset"><Icon name="refresh" :size="14"/></button>
      </div>
    </template>
    <div v-if="failed" class="empty">{{ t('无法启用 WebGL，请检查浏览器图形加速。','WebGL unavailable. Check browser graphics acceleration.') }}</div>
  </div>
</template>
