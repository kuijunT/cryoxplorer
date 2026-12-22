<script setup lang="ts">
import { computed, ref } from 'vue'

const props = defineProps<{ text: string }>()
const emit = defineEmits<{ edit: [text: string] }>()
const top = ref(0)
const left = ref(0)
const lineHeight = 24
const lines = computed(() => props.text.split(/\r\n?|\n/))
// Paint only the visible lines, even for a large imported block of coordinates.
const start = computed(() => Math.max(0, Math.floor(top.value / lineHeight) - 1))
const visible = computed(() => lines.value.slice(start.value, start.value + 11).map(line => {
  const token = line.match(/^\s*(?:#[\w_]+|%\w+|[!;].*)/)?.[0] ?? ''
  return { token, rest: line.slice(token.length) }
}))
function scroll(event: Event) {
  const area = event.target as HTMLTextAreaElement
  top.value = area.scrollTop
  left.value = area.scrollLeft
}
</script>
<template>
  <div class="cell-editor" :style="{'--cell-line':lineHeight+'px', '--gutter-width':Math.max(4,String(lines.length).length+2)+'ch'}">
    <div aria-hidden="true" class="cell-paint" :style="{transform:'translateY('+(start*lineHeight-top)+'px)'}">
      <div v-for="(line, i) in visible" :key="start+i" class="cell-line">
        <span class="line-number">{{start+i+1}}</span>
        <span class="cell-source"><span :style="{transform:'translateX(' + -left + 'px)'}"><span class="cell-token">{{line.token}}</span>{{line.rest}}</span></span>
      </div>
    </div>
    <textarea id="control-raw-seed" aria-label="AIRSS .cell" :value="text" rows="5" wrap="off" spellcheck="false" autocapitalize="off"
      @input="emit('edit', ($event.target as HTMLTextAreaElement).value)" @scroll="scroll"></textarea>
  </div>
</template>
