<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api } from '../api'
import { environment } from '../stores/workspace'
import type { Generation, ParameterRule, SymmetryOptions } from '../api/types'
import { t } from '../locales'
import { displayValue } from './parameterText'
import CrystalFields from './CrystalFields.vue'
import { cellPreview, integrationSteps, orderedFields, parameterDefaults } from './methods'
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
const units: Record<string, string> = { symprec: 'Å', angle_tolerance: '°' }
const revision = ref(0)
const symmetry = ref<SymmetryOptions>()
const symmetryError = ref('')
const crystalFields = ['hall_number', 'conventional', 'lattice', 'sites', 'element_pairs']
const disabledType = computed(() => Math.abs(Number(values.value.guide_factor) - 1) < 1e-4)
const multiplier = computed(() => values.value.conventional === false ? symmetry.value?.cell_multiplier ?? 0 : 1)
const effectiveSteps = computed(() => values.value.step_lr == null ? values.value.ode_steps : integrationSteps(Number(values.value.step_lr)))
const errors = computed(() => {
  const result: Record<string,string> = {}
  if (values.value.anneal_type && disabledType.value) result.anneal_type = t('请关闭类型退火或更改引导强度','Disable type annealing or change guidance')
  if (values.value.hall_number && symmetryError.value) result.hall_number = symmetryError.value
  if (values.value.step_lr != null && !Number.isSafeInteger(effectiveSteps.value))
    result.step_lr = t('积分步长过小','Integration step is too small')
  return result
})
watch([() => values.value.space_group, () => values.value.hall_number], ([number, hall], _, cleanup) => {
  if (!props.rules.hall_number) return
  symmetryError.value = ''
  if (number !== symmetry.value?.space_group) symmetry.value = undefined
  if (typeof number !== 'number' || number < 1 || number > 230 || !Number.isInteger(number)) return
  let current = true
  const timer = setTimeout(async () => {
    const url = '/environments/' + environment.value + '/pyxtal-symmetry?space_group=' + number
    try {
      const options = await api<SymmetryOptions>(url + (hall ? '&hall_number=' + hall : ''))
      if (current) symmetry.value = options
    } catch (error) {
      if (!current) return
      symmetryError.value = (error as Error).message
      if (hall) {
        const fallback = await api<SymmetryOptions>(url).catch(() => undefined)
        if (current) symmetry.value = fallback
      }
    }
  }, 120)
  cleanup(() => { current = false; clearTimeout(timer) })
}, { immediate: true })
function disabled(key: string) {
  if (key === 'factor') return !!values.value.lattice
  if (key === 'ode_steps') return values.value.step_lr != null
  if (key === 'anneal_type') return disabledType.value && !values.value.anneal_type
  return values.value.n_steps_corrector === 0 && (key.endsWith('_snr') || key.endsWith('_max_step_size'))
}
function description(key: string) {
  const rule = props.rules[key]
  const bounds = [rule.min != null ? '≥ ' + rule.min : rule.exclusiveMin != null ? '> ' + rule.exclusiveMin : '',
    rule.max != null ? '≤ ' + rule.max : ''].filter(Boolean)
  return [t('默认 ', 'Default ') + displayValue(rule.default), ...bounds].join(' · ')
}
const changed = computed(() => keys.value.filter(k => values.value[k] !== defaults.value[k]))
const previews = computed(() => {
  if (props.method !== 'pyxtal.formula') return []
  return props.inputs.slice(0, 4).map(formula => cellPreview(formula, Number(values.value.formula_units) * multiplier.value))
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
  revision.value++
}
function validate() {
  const input = root.value?.querySelector<HTMLElement>('input.invalid, input:invalid, select.invalid, select:invalid, .has-error input, .error-text')
  if (!input) return !Object.keys(errors.value).length
  const panel = input.closest('details')
  if (panel) panel.open = true
  input.focus()
  return false
}
defineExpose({ changed, validate })
</script>

<template>
  <div ref="root">
    <ParameterGroups :method="method" :fields="keys" :changed="changed" :required="required" :errors="errors" @reset="reset">
      <template #action="{field}">
        <small class="control-range" v-if="rules[field].default!=null || rules[field].min!=null || rules[field].exclusiveMin!=null">{{description(field)}}</small>
      </template>
      <template #default="{field}">
        <CrystalFields v-if="crystalFields.includes(field)" :key="field+revision" v-model="params" :field="field" :options="symmetry"/>
        <select v-else-if="rules[field].type==='choice'" :id="'control-'+field" :data-test="'param-'+field"
          :value="values[field]" @change="params={...params,[field]:($event.target as HTMLSelectElement).value}">
          <option v-for="name in rules[field].choices" :value="name" :key="name">{{name}}</option>
        </select>
        <input v-else-if="rules[field].type==='boolean'" :disabled="disabled(field)" type="checkbox" :id="'control-'+field"
          :aria-describedby="'hint-'+field"
          :data-test="'param-'+field" :checked="!!values[field]"
          @change="params={...params,[field]:($event.target as HTMLInputElement).checked}">
        <input v-else type="number" :id="'control-'+field" :data-test="'param-'+field" :value="field==='ode_steps'?effectiveSteps:values[field]" :disabled="disabled(field)"
          :aria-describedby="'hint-'+field+(units[field]?' unit-'+field:'')"
          :required="!rules[field].optional" :step="rules[field].type==='integer'?1:'any'"
          :min="rules[field].min ?? rules[field].exclusiveMin" :max="rules[field].max"
          :class="{invalid:outOfBounds(field)}" :aria-invalid="outOfBounds(field)"
          :placeholder="field==='step_lr'?t('自动','Auto'):rules[field].optional?t('不限','Any'):undefined"
          @input="setNumber(field, $event.target as HTMLInputElement)">
        <span v-if="units[field]" :id="'unit-'+field" class="parameter-unit">{{units[field]}}</span>
      </template>
      <template #preview>
        <div v-if="previews.length" class="cell-preview">
          <span>{{t('预计常规晶胞','Expected conventional cell')}}</span>
          <b v-for="(preview, i) in previews" :key="i">
            <span v-if="preview" class="cell-input">{{inputs[i]}} × {{values.formula_units}}{{multiplier>1?' × '+multiplier:''}} → </span>
            {{preview ? preview.formula+' · '+preview.total+t(' 个原子',' atoms') : t('提交前核对输入','Check input before submission')}}
          </b>
          <span v-if="inputs.length>4">…</span>
        </div>
      </template>
    </ParameterGroups>
    <p class="notice warn" v-if="symmetryError && !values.hall_number">{{symmetryError}}</p>
    <p class="muted space" v-if="values.n_steps_corrector===0">{{t('校正已关闭，信噪比和最大校正步长不参与采样。','Correction is off. SNR and maximum corrector step sizes are inactive.')}}</p>
    <p class="muted space" v-if="rules.anneal_type && disabledType">{{t('引导强度接近 1 时模型跳过类型退火，已禁用该选项。','Type annealing is disabled because the sampler skips it when guidance is near 1.')}}</p>
    <p class="muted space" v-if="rules.step_lr" data-test="effective-steps">
      {{t('积分步数','Integration steps')}} {{effectiveSteps}} · {{t('填写 step_lr 后由步长决定，清空可直接指定步数。','Set step_lr to derive the count. Clear it to enter a step count.')}}
    </p>
    <p class="notice warn" v-if="values.record_trajectories">{{t('生成轨迹会增加内存和磁盘用量。可在文件页下载，与弛豫轨迹分开保存。','Generation trajectories use extra memory and disk. Download them in Files, separate from relaxation trajectories.')}}</p>
  </div>
</template>
