<script setup lang="ts">
const makeBlob = (s: string) => new Blob([s], { type: "text/plain" })
import { position } from '../stores/position'
import { computed, ref, toRef, watch, nextTick, onBeforeUnmount } from 'vue'
import { api, query, download } from '../api'
import { activeTask, connected, current, demo, desktopSsh, report } from '../stores/workspace'
import { t, label, hint } from '../locales'
import Icon from '../components/Icon.vue'
import { ElSwitch } from 'element-plus'
const kind = toRef(position, 'log_kind')
const part = toRef(position, 'log_part')
const parts = computed(() => current.value?.resources?.systems?.find(row => row.formula === activeTask.value)?.parts)
const split = computed(() => parts.value && ['worker','ap','slurm','performance'].includes(kind.value))
watch(activeTask, () => { part.value = 0 })
const log = ref('')
const output = ref<HTMLPreElement>()
const following = ref(true)
const search = toRef(position, 'log_search')
const level = toRef(position, 'log_level')
const date = toRef(position, 'log_date')
const visible = computed(() => {
  const term = search.value.toLowerCase()
  return log.value.split('\n').filter(line => {
    if (!line.toLowerCase().includes(term)) return false
    if (kind.value !== 'events' || (!level.value && !date.value)) return true
    try {
      const row = JSON.parse(line)
      return (!level.value || row.level === level.value) && (!date.value || row.time?.startsWith(date.value))
    } catch { return false }
  }).join('\n')
})
const problem = computed(() => visible.value.split('\n').reverse().find(line => /error|failed|timeout|interrupted|warning/i.test(line)))
let offset: number | undefined
let serial = 0
let reading = 0
async function read(reset = false) {
  const run = current.value
  if (reset) { log.value = ''; offset = undefined; serial++ }
  if (!run || !activeTask.value || !connected.value) return
  if (reading === serial && !reset) return
  const id = ++serial
  reading = id
  try {
    const source = split.value ? kind.value + '-' + part.value : kind.value
    const page = await api<{ offset: number; reset: boolean; text: string }>(`/experiments/${run.id}/logs` + query({ task: activeTask.value, kind: source, offset }))
    if (id !== serial) return
    log.value = ((page.reset ? '' : log.value) + page.text).slice(-250000)
    offset = page.offset
    await nextTick()
    if (output.value && (following.value || reset)) output.value.scrollTop = output.value.scrollHeight
  } catch (error) { if (id === serial) { following.value = false; report(error) } }
  finally { if (reading === id) reading = 0 }
}
watch(() => current.value?.id, () => {
  if (!current.value?.systems.includes(activeTask.value)) activeTask.value = current.value?.systems[0] || ''
}, { immediate: true })
watch([activeTask, kind, part, () => current.value?.id], () => { void read(true) }, { immediate: true })
watch(connected, online => {
  if (!online && desktopSsh.value) serial++
  else void read(!desktopSsh.value)
})
const timer = window.setInterval(() => { if (following.value && !document.hidden) void read() }, 5000)
onBeforeUnmount(() => { serial++; window.clearInterval(timer) })
</script>
<template>
  <section v-if="current" class="card space">
    <div class="filters">
      <select v-model="activeTask" :aria-label="t('体系','System')">
        <option v-for="s in current.systems" :key="s">{{s}}</option>
      </select>
      <select v-model="kind" :aria-label="t('日志来源','Source')">
        <option v-for="k in ['events','manager','worker','generation','ap','slurm']" :key="k" :value="k">{{label(k)}}</option>
        <option v-if="parts" value="performance">{{t('批次与缓存','Batches and cache')}}</option>
      </select>
      <select v-if="split && parts && parts>1" v-model.number="part" :aria-label="t('搜索进程','Worker')">
        <option v-for="n in parts" :key="n" :value="n-1">{{t('进程','Worker')}} {{n}}</option>
      </select>
      <template v-if="kind==='events'&&!demo">
        <select v-model="level" :aria-label="t('级别','Level')">
          <option value="">{{t('全部级别','All levels')}}</option><option>INFO</option><option>ERROR</option>
        </select>
        <label class="inline">UTC <input type="date" v-model="date" :aria-label="t('事件日期','Event date')"></label>
      </template>
      <label class="input-icon"><Icon name="search"/><input v-model="search" maxlength="512" :placeholder="t('查找日志行','Find lines')"></label>
      <span class="grow"></span>
      <label class="inline"><ElSwitch v-model="following"/>{{ t('跟随','Follow') }}</label>
      <button class="icon" @click="read(true)" :title="t('读取最新日志','Reload tail')"><Icon name="refresh"/></button>
      <button class="icon" :disabled="!visible" :title="t('导出显示内容','Save visible lines')"
        @click="download(makeBlob(visible),kind+'.log')"><Icon name="download"/></button>
    </div>
    <p v-if="problem" class="notice warn inset">{{ hint(problem) }}</p>
    <pre class="terminal" ref="output">{{ visible || t('暂无日志或无匹配行','No log or matching lines') }}</pre>
  </section>
  <p class="muted space">{{demo?t('模拟日志，仅用于演示。','Illustrative log only.'):t('仅按需读取日志尾部。原始日志可能包含路径等信息，分享前请仔细检查。','Only log tails are read. Inspect raw logs for paths and sensitive information before sharing.')}}</p>
</template>
