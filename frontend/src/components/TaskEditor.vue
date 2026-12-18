<script setup lang="ts">
import { t } from '../locales'
import type { TaskRow } from '../stores/setup'
defineProps<{ mode: string; trial: boolean; cell: boolean }>()
const rows = defineModel<TaskRow[]>({ required: true })
function add() {
  let i = rows.value.length + 1
  while (rows.value.some(row => row.id === 'task-' + i)) i++
  rows.value.push({ id: 'task-' + i, text: '' })
}
</script>
<template>
  <div class="stack">
    <div class="row"><b>{{t('任务列表','Task list')}}</b><span class="grow"/>
      <button type="button" class="button small" :disabled="trial||rows.length>=10000" @click="add">{{t('添加任务','Add task')}}</button></div>
    <div v-for="(item,i) in rows" :key="i" class="task-edit">
      <label>{{t('任务编号','Task ID')}}<input required maxlength="128" v-model.trim="item.id" data-test="task-id"></label>
      <label v-if="mode!=='unconditional'">{{mode==='chemical_system'?t('元素集合','Element set'):cell?t('完整晶胞化学式','Full cell formula'):t('化学式','Formula')}}
        <input required v-model="item.text" data-test="task-input" :placeholder="mode==='chemical_system'?'Li O':cell?'Na4Cl4':'NaCl'"></label>
      <span v-else class="muted">{{t('由模型决定组成','Composition determined by model')}}</span>
      <button type="button" class="button small" :disabled="rows.length===1" @click="rows.splice(i,1)">{{t('移除','Remove')}}</button>
    </div>
    <small>{{t('编号必须唯一，使用英文字母、数字、点、横线或下划线。各任务共享同一模型和参数。','Use unique IDs with letters, digits, dots, hyphens or underscores. Tasks share one model and parameter set.')}}</small>
  </div>
</template>
