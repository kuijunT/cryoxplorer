<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { label, num, t, time } from '../locales'
import type { Experiment } from '../api/types'
import { canRecycle, current, openExperiment, runTitle, selected, totals } from '../stores/workspace'
import Icon from './Icon.vue'
import ExperimentMenu from './ExperimentMenu.vue'
import Badge from './Badge.vue'

const props = defineProps<{ items: Experiment[]; mini?: boolean }>()
const emit = defineEmits<{ trash: [Experiment] }>()
const checks = defineModel<string[]>('checks', { default: () => [] })
const scroll = defineModel<number>('scroll', { default: 0 })
const selectable = computed(() => props.items.filter(row => canRecycle(row)).map(row => row.id))
const scroller = ref<HTMLDivElement>()
onMounted(() => {
  if (!props.mini && scroller.value) scroller.value.scrollTop = scroll.value
})
function select(id: string) {
  if (props.mini) selected.value = id
  else openExperiment(id)
}
</script>
<template>
  <div ref="scroller" class="table-scroll" @scroll="scroll=scroller?.scrollTop||0">
    <table class="run-table" :class="{mini}">
      <thead><tr>
        <th v-if="!mini" class="run-check">
          <input type="checkbox" :aria-label="t('选择全部可移除实验','Select all removable experiments')"
            :disabled="!selectable.length" :checked="!!selectable.length && checks.length===selectable.length"
            :indeterminate="!!checks.length && checks.length<selectable.length"
            @change="checks=($event.target as HTMLInputElement).checked?[...selectable]:[]">
        </th>
        <th>{{ t('实验名称','Experiment') }}</th><th class="method">{{ t('计算方法','Method') }}</th>
        <th>{{ t('进度','Progress') }}</th><th>{{ t('状态','Status') }}</th>
        <th v-if="!mini">{{ t('上次同步','Last synced') }}</th><th :aria-label="label('detail')"></th>
      </tr></thead>
      <tbody>
        <tr v-for="row in items" :key="row.id"  :tabindex="mini ? 0 : undefined" :class="{selected: mini ? row.id === current?.id : checks.includes(row.id)}"
          @click="select(row.id)" @keydown.enter.self="select(row.id)">
          <td v-if="!mini" class="run-check" @click.stop>
            <input type="checkbox" v-model="checks" :value="row.id" :disabled="!canRecycle(row)"
              :aria-label="t('选择','Select')+' · '+row.name" :title="!canRecycle(row)?t('实验活动中或状态未知','Active or unknown state'):row.name">
          </td>
          <td><button class="run-title" :title="row.name" @click.stop="openExperiment(row.id)">{{ row.name }}</button>
            <small v-if="!mini">{{ row.id.slice(0,8) }} · {{ time(row.created) }} {{ row.imported ? ' · ' + t('只读','Read-only') : '' }}</small>
          </td>
          <td class="method">
            {{ runTitle(row) }}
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
          <td @click.stop>
            <button v-if="mini" class="icon" :title="label('detail')" :aria-label="label('detail')+' · '+row.name" @click="openExperiment(row.id)"><Icon name="arrow" :size="16"/></button>
            <ExperimentMenu v-else :run="row" @trash="emit('trash',row)"/>
          </td>
        </tr>
      </tbody>
    </table>
    <div v-if="!items.length" class="empty">{{ t('没有匹配的实验','No matching experiments') }}</div>
  </div>
</template>
