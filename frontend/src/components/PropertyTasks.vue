<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ConditionRule } from '../api/types'
import { t } from '../locales'
import { targetLabel } from './parameterText'
import { invalidTarget, parseTargets, targetRange, type TaskRow } from './targets'
import Icon from './Icon.vue'

const props = defineProps<{ rules: ConditionRule[]; trial: boolean }>()
const rows = defineModel<TaskRow[]>({ required: true })
const pasted = ref('')
const issue = ref('')
const example = computed(() => ['task_id,' + props.rules.map(r => r.key).join(','),
  'sample-1,' + props.rules.map(r => Array.isArray(r.example) ? r.example.join(' ') : r.example).join(',')].join('\n'))
function add() {
  let i = rows.value.length + 1
  const used = new Set(rows.value.map(row => row.id))
  while (used.has('task-' + i)) i++
  rows.value.push({ id: 'task-' + i, text: '', values: {} })
}
function update(row: TaskRow, key: string, event: Event) {
  row.values = { ...row.values, [key]: (event.target as HTMLInputElement).value }
}
function replace(text: string, file = false) {
  try {
    rows.value = parseTargets(text, props.rules, file)
    issue.value = ''
    pasted.value = ''
  } catch (error) {
    issue.value = t('请核对表头、目标范围和任务编号，出错行 ', 'Check header, target bounds and IDs at line ') + (error as Error).message
  }
}
async function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (file.size > 3000000) {
    issue.value = t('CSV 文件超过 3 MB', 'CSV exceeds 3 MB')
    return
  }
  try {
    replace(new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer()), true)
  } catch { issue.value = t('请使用 UTF-8 CSV 文件', 'Use a UTF-8 CSV file') }
}
</script>

<template>
  <section class="stack property-tasks" data-test="property-tasks">
    <div class="row wrap">
      <b>{{t('性质目标','Property targets')}}</b><span class="grow"/>
      <button class="button small" type="button" @click="add" :disabled="trial || rows.length>=10000">{{t('添加任务','Add task')}}</button>
    </div>
    <small>{{t('每行对应一个任务，同行条件配对。任务编号需唯一。所有任务共享模型和采样参数。',
      'One task per row. Targets on a row stay together. Use unique IDs and a shared model and sampler.')}}</small>
    <details v-if="!trial">
      <summary>{{t('粘贴多行或导入 CSV','Paste rows or import CSV')}}</summary>
      <div class="stack">
        <small>{{t('导入将替换当前任务。CSV 需表头，可省略 task_id 列。粘贴支持逗号或制表符分隔，可省略表头。',
          'Import replaces all tasks. CSV requires a header. The task_id column is optional. Paste comma or tab separated values with or without a header.')}}</small>
        <textarea v-model="pasted" rows="4" :placeholder="example" data-test="target-paste" :aria-label="t('批量目标','Bulk targets')"/>
        <div class="row wrap">
          <button class="button small" type="button" @click="replace(pasted)" :disabled="!pasted.trim()">{{t('替换任务','Replace tasks')}}</button>
          <label class="button small"><Icon name="upload" :size="15"/>{{t('导入 CSV','Import CSV')}}
            <input type="file" accept=".csv" hidden @change="upload" data-test="target-csv">
          </label>
        </div>
        <p class="notice error" role="alert" v-if="issue">{{issue}}</p>
      </div>
    </details>
    <div v-for="(row,index) in rows" :key="index" class="task-edit" :class="{joint:rules.length>1}">
      <label>{{t('任务编号','Task ID')}}<input required maxlength="128" v-model.trim="row.id" data-test="task-id"></label>
      <label v-for="rule in rules" :key="rule.key">
        <span>{{targetLabel(rule.key)}}{{rule.unit ? ' (' + rule.unit + ')' : ''}}
          <small v-if="targetRange(rule)" class="muted"> · {{targetRange(rule)}}</small>
        </span>
        <input :type="['integer','number'].includes(rule.type)?'number':'text'" required
          :value="row.values?.[rule.key]??''" :step="rule.type==='integer'?1:'any'" :data-test="'target-'+rule.key"
          :min="rule.min??rule.exclusiveMin" :max="rule.max" @input="update(row,rule.key,$event)"
          :class="{invalid:row.values?.[rule.key] && invalidTarget(row,rules)===rule.key}"
          :placeholder="Array.isArray(rule.example)?rule.example.join(' '):String(rule.example)">
      </label>
      <button class="button small" type="button" :disabled="rows.length===1" @click="rows.splice(index,1)">{{t('移除','Remove')}}</button>
    </div>
  </section>
</template>
