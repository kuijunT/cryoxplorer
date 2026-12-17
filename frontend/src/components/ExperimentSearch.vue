<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { ElDialog } from 'element-plus'
import { experiments, matchesExperiment } from '../stores/workspace'
import { label, t, time } from '../locales'
import Icon from './Icon.vue'
import Badge from './Badge.vue'

const open = defineModel<boolean>({ required: true })
const emit = defineEmits<{ choose: [id: string] }>()
const input = ref<HTMLInputElement>()
const term = ref('')
const cursor = ref(0)
const matches = computed(() => !open.value ? [] : experiments.value.filter(row => matchesExperiment(row, term.value)))
watch(open, () => { term.value = ''; cursor.value = 0 })
watch(term, () => { cursor.value = 0 })
function focusSearch() {
  // Element Plus moves focus to the dialog container on its next Vue tick.
  requestAnimationFrame(() => input.value?.focus())
}
function choose(id: string) {
  open.value = false
  emit('choose', id)
}
async function handleKey(event: KeyboardEvent) {
  if (event.isComposing || !matches.value.length) return
  if (event.key === 'Enter') {
    // Closing restores focus to the trigger, which would also receive this Enter.
    event.preventDefault()
    const selected = matches.value[cursor.value]
    if (selected) choose(selected.id)
    return
  }
  if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
  event.preventDefault()
  const count = matches.value.length
  cursor.value = (cursor.value + (event.key === 'ArrowDown' ? 1 : -1) + count) % count
  await nextTick()
  document.getElementById('quick-result-' + cursor.value)?.scrollIntoView({ block: 'nearest' })
}
</script>

<template>
  <ElDialog v-model="open" class="quick-find" :title="t('搜索实验','Search experiments')" width="min(570px,94vw)"
    :show-close="false" append-to-body destroy-on-close @open-auto-focus="focusSearch">
    <template #header>
      <div class="search-field">
        <Icon name="search" :size="20"/>
        <input ref="input" v-model="term" role="combobox" aria-autocomplete="list" aria-controls="quick-results"
          :aria-label="t('搜索实验','Search experiments')" :aria-expanded="open" autocomplete="off"
          :aria-activedescendant="matches[cursor] ? 'quick-result-'+cursor : undefined"
          :placeholder="t('查找实验、化学式或计算方法','Find an experiment, formula or method')" @keydown="handleKey">
        <button class="icon" :aria-label="t('关闭','Close')" @click="open=false"><Icon name="close"/></button>
      </div>
    </template>
    <div id="quick-results" class="quick-results" role="listbox" :aria-label="label('experiments')">
      <button v-for="(run,index) in matches" :key="run.id" :id="'quick-result-'+index"
        role="option" tabindex="-1" :aria-selected="index===cursor" @click="choose(run.id)" @pointermove="cursor=index">
        <Icon name="experiments"/>
        <span><b>{{run.name}}</b><small>{{ run.mode==='replay' ? label('replay') : run.generator.toUpperCase() }} · {{time(run.created)}}</small></span>
        <Badge :state="run.state?.status"/>
        <Icon name="enter" :size="16"/>
      </button>
    </div>
    <div v-if="!matches.length" class="empty">{{t('没有匹配的实验','No matching experiments')}}</div>
    <template #footer>
      <small><kbd>↑</kbd><kbd>↓</kbd>{{ t('选择','Select') }} <kbd>Enter</kbd>{{ t('打开','Open') }} <kbd>Esc</kbd>{{ t('关闭','Close') }}</small>
    </template>
  </ElDialog>
</template>
