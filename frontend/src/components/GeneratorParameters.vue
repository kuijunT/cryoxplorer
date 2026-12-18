<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Generation, ParameterRule } from '../api/types'
import { t } from '../locales'
import { cellPreview, orderedFields, parameterDefaults } from './methods'
import { parameterHelp } from './parameterText'
import ParameterGroups from './ParameterGroups.vue'

const props = defineProps<{
  method: string
  rules: Record<string, ParameterRule>
  inputs: string[]
}>()
const params = defineModel<Generation['parameters']>({ required: true })
const defaults = computed(() => parameterDefaults(props.rules))
const values = computed(() => ({ ...defaults.value, ...params.value }))
const keys = computed(() => orderedFields(props.method, Object.keys(props.rules)))
const required = computed(() => keys.value.filter(k => k === 'space_group'))
const changed = computed(() => keys.value.filter(k => values.value[k] !== defaults.value[k]))
const previews = computed(() => {
  if (props.method !== 'pyxtal.formula') return []
  return props.inputs.slice(0, 4).map(formula => cellPreview(formula, Number(values.value.formula_units)))
})
const root = ref<HTMLElement>()

function setNumber(key: string, input: HTMLInputElement) {
  // A null target clears a registered filter. Required inputs stay empty until valid.
  params.value = { ...params.value, [key]: input.value ? input.valueAsNumber : null }
}
function outOfBounds(key: string) {
  const value = values.value[key]
  const rule = props.rules[key]
  return typeof value === 'number' && rule.exclusiveMin !== undefined && value <= rule.exclusiveMin
}
function reset() {
  params.value = { ...defaults.value }
}
function validate() {
  const input = root.value?.querySelector<HTMLInputElement>('input.invalid, input:invalid')
  if (!input) return true
  const panel = input.closest('details')
  if (panel) panel.open = true
  input.focus()
  return false
}
defineExpose({ validate })
</script>

<template>
  <div ref="root">
    <ParameterGroups :method="method" :fields="keys" :changed="changed" :required="required" @reset="reset">
      <template #default="{field}">
        <input v-if="rules[field].type==='boolean'" type="checkbox" :id="'control-'+field"
          :data-test="'param-'+field" :checked="!!values[field]"
          @change="params={...params,[field]:($event.target as HTMLInputElement).checked}">
        <input v-else type="number" :id="'control-'+field" :data-test="'param-'+field" :value="values[field]"
          :required="!rules[field].optional" :step="rules[field].type==='integer'?1:'any'"
          :min="rules[field].min ?? rules[field].exclusiveMin" :max="rules[field].max"
          :class="{invalid:outOfBounds(field)}" :aria-invalid="outOfBounds(field)"
          :placeholder="rules[field].optional?t('不限','Any'):undefined"
          @input="setNumber(field, $event.target as HTMLInputElement)">
        <small :title="field">{{parameterHelp(field)}}</small>
      </template>
      <template #preview>
        <div v-if="previews.length" class="cell-preview">
          <span>{{t('预计常规晶胞','Expected conventional cell')}}</span>
          <b v-for="(preview, i) in previews" :key="i">
            {{preview ? preview.formula+' · '+preview.total+t(' 个原子',' atoms') : t('提交前核对输入','Check input before submission')}}
          </b>
          <span v-if="inputs.length>4">…</span>
        </div>
      </template>
    </ParameterGroups>
  </div>
</template>
