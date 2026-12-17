<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { label, num, t, time } from '../locales'
import type { Experiment } from '../api/types'
import { current, go, selected, totals } from '../stores/workspace'
import Icon from './Icon.vue'
import Badge from './Badge.vue'

const props = defineProps<{ items: Experiment[]; mini?: boolean }>()
const scroller = ref<HTMLDivElement>()
onMounted(() => {
  if (props.mini || !scroller.value) return
  const list = scroller.value
  const row = list.querySelector('tr.selected')
  if (!row) return
  // Reveal a search result in a long list without moving the whole page.
  const overflow = row.getBoundingClientRect().bottom - list.getBoundingClientRect().bottom
  if (overflow > 0) list.scrollTop = Math.ceil(overflow)
})
</script>
<template>
  <div ref="scroller" class="table-scroll">
    <table class="run-table" :class="{mini}">
      <thead><tr>
        <th>{{ t('实验名称','Experiment') }}</th><th class="method">{{ t('计算方法','Method') }}</th>
        <th>{{ t('进度','Progress') }}</th><th>{{ t('状态','Status') }}</th>
        <th v-if="!mini">{{ t('上次同步','Last synced') }}</th><th :aria-label="label('analysis')"></th>
      </tr></thead>
      <tbody>
        <tr v-for="row in items" :key="row.id" tabindex="0" :class="{selected: row.id === current?.id}"
          :aria-selected="row.id === current?.id" @click="selected=row.id" @keydown.enter.self="selected=row.id">
          <td><b class="run-title" :title="row.name">{{ row.name }}</b>
            <small v-if="!mini">{{ row.id.slice(0,8) }} · {{ time(row.created) }} {{ row.imported ? ' · ' + t('只读','Read-only') : '' }}</small>
          </td>
          <td class="method">
            {{ row.mode==='replay' ? label('replay') : row.generator.toUpperCase() }}
            <small>{{ row.backend === 'symmetrix' ? 'Symmetrix' : row.backend || t('只生成','Generation only') }}</small>
          </td>
          <td>
            <div class="progress-line">
              <progress :value="totals(row).pct ?? undefined" max="100" :class="row.state?.status" :aria-label="row.name"></progress>
              <span>{{ totals(row).pct === null ? '—' : Math.floor(totals(row).pct!) + '%' }}</span>
            </div>
            <small v-if="!mini">{{ num(totals(row).attempted) }} / {{ num(row.attempts) }}</small>
          </td>
          <td><Badge :state="row.state?.status"/></td>
          <td v-if="!mini">{{ time(row.state?.updated) }}</td>
          <td><button class="icon" :title="label('analysis')" :aria-label="label('analysis') + ' · ' + row.name" @click.stop="go('analysis', row.id)"><Icon name="arrow" :size="16"/></button></td>
        </tr>
      </tbody>
    </table>
    <div v-if="!items.length" class="empty">{{ t('没有匹配的实验','No matching experiments') }}</div>
  </div>
</template>
