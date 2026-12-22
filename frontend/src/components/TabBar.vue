<script setup lang="ts" generic="T extends string">
import { nextTick, ref, watch } from 'vue'

const props = defineProps<{ items: readonly { key: T; title: string }[]; label: string }>()
const selected = defineModel<T>({ required: true })
const bar = ref<HTMLElement>()
function move(event: KeyboardEvent) {
  const keys = props.items.map(item => item.key)
  const index = keys.indexOf(selected.value)
  const to = { ArrowLeft: index + keys.length - 1, ArrowRight: index + 1, Home: 0, End: keys.length - 1 }
  if (!(event.key in to)) return
  event.preventDefault()
  selected.value = keys[to[event.key as keyof typeof to] % keys.length]
  void nextTick(() => bar.value?.querySelector<HTMLButtonElement>('[aria-selected=true]')?.focus())
}
watch(selected, () => {
  const row = bar.value
  const item = row?.querySelector<HTMLElement>('[aria-selected=true]')
  if (row && item && row.scrollWidth > row.clientWidth) row.scrollLeft = item.offsetLeft - 12
}, { flush: 'post' })
</script>
<template>
  <div ref="bar" class="module-tabs" role="tablist" :aria-label="label" @keydown="move">
    <button v-for="item in items" :key="item.key" role="tab" type="button"
      :aria-selected="selected===item.key" :tabindex="selected===item.key?0:-1"
      @click="selected=item.key">{{item.title}}</button>
  </div>
</template>
