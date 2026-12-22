<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElDialog } from 'element-plus'
import type { Generation, ParameterRule, Profile, Settings } from '../api/types'
import { t } from '../locales'
import { config } from '../stores/workspace'
import { restoredParameters, templateMethod } from './methods'
import { namedProfile } from './modelProfiles'
import { displayValue, parameterLabel } from './parameterText'
import { mergeSeed, seedValues } from './seed'
import Icon from './Icon.vue'

const props = defineProps<{
  method: string
  current: Settings
  profiles: Profile[]
  rules: Record<string, ParameterRule>
  disabled?: boolean
  seedFields: string[]
}>()
const emit = defineEmits<{
  apply: [value: { count: number; parameters?: Generation['parameters']; seed?: string }]
}>()
const visible = ref(false)
const name = ref('')
const matches = computed(() => Object.entries(config.value?.templates ?? {}).filter(
  ([, value]) => templateMethod(value, props.profiles) === props.method
    && (!value.generation?.model_id || value.generation.model_id === props.current.generation?.model_id)))
function open() {
  name.value = matches.value[0]?.[0] ?? ''
  visible.value = true
}
const preview = computed(() => {
  const source = matches.value.find(([key]) => key === name.value)?.[1]
  if (!source) return
  const current = props.current
  const preset = namedProfile(props.profiles.filter(p => p.available), source.profile)
  const count = source.options.num_structures
  const changes: { key: string; from: string; to: string }[] = []
  function compare(key: string, before: unknown, after: unknown) {
    if (JSON.stringify(before) !== JSON.stringify(after)) changes.push({ key, from: displayValue(before), to: displayValue(after) })
  }
  compare('count', current.options.num_structures, count)
  if (props.method === 'airss.formula') {
    const template = source.seed ?? preset?.seed
    if (template === undefined || current.seed === undefined) return
    const merged = mergeSeed(current.seed, template, current.formulas ?? [], props.seedFields)
    const before = seedValues(current.seed)
    const after = seedValues(merged.text)
    for (const key of new Set([...Object.keys(before), ...Object.keys(after)])) {
      compare(key, before[key as keyof typeof before], after[key as keyof typeof after])
    }
    return { changes, values: { count, seed: merged.text }, formulas: source.formulas, ...merged }
  }
  const params = source.generation?.parameters ?? preset?.parameters
  if (!current.generation || !params) return
  const incoming = restoredParameters(props.method, props.rules, params, preset?.parameters)
  const parameters = { ...current.generation.parameters }
  for (const [key, value] of Object.entries(incoming)) {
    if (!Object.hasOwn(props.rules, key)) return
    compare(key, parameters[key] ?? props.rules[key].default, value)
    parameters[key] = value
  }
  return { changes, values: { count, parameters }, formulas: undefined, incompatible: false, hasPairs: false, complex: false }
})
function apply() {
  if (!preview.value) return
  emit('apply', preview.value.values)
  visible.value = false
}
</script>
<template>
  <button class="button small" type="button" :disabled="disabled || !matches.length" @click="open" data-test="apply-template"
    :title="matches.length?t('预览同一方法的模板','Preview templates for this method'):t('此方法还没有模板','No templates for this method')">
    <Icon name="templates" :size="15"/>{{t('使用模板','Use template')}}<Icon name="down" :size="14"/>
  </button>
  <ElDialog v-model="visible" :title="t('应用生成参数','Apply generation settings')" width="min(540px,94vw)" append-to-body>
    <div class="stack">
      <label>{{t('选择模板','Choose template')}}
        <select v-model="name" data-test="template-picker"><option v-for="[key] in matches" :key="key" :value="key">{{key}}</option></select>
      </label>
      <p>{{t('保留当前体系、任务编号、生成器配置、弛豫和计算资源。','Keep the current inputs, task IDs, generator configuration, relaxation and compute resources.')}}</p>
      <template v-if="preview">
        <p v-if="(preview.complex || preview.hasPairs) && preview.formulas?.length" class="muted">
          {{t('模板原体系','Original systems')}} · {{preview.formulas.slice(0,8).join(' · ')}}{{preview.formulas.length>8?' …':''}}
        </p>
        <p v-if="preview.complex" class="notice warn">{{t('仅复制可识别的生成参数。请核对 AIRSS 结构生成模板（.cell），结构块和复杂指令保持原样。','Only recognized parameters are copied. Check the AIRSS structure generation template (.cell). Structural blocks and complex directives are preserved.')}}</p>
        <p v-if="preview.incompatible" class="notice warn">{{t('元素对与当前体系不匹配，保留当前最小间距和元素对规则。','Different elements detected. Existing separations and pair rules will be kept.')}}</p>
        <p v-else-if="preview.hasPairs" class="notice warn">{{t('含元素对规则，请核对它们是否适用于当前所有体系。','Check that the pair rules apply to every current system.')}}</p>
        <table v-if="preview.changes.length" class="template-changes">
          <thead><tr><th>{{t('参数','Parameter')}}</th><th>{{t('当前','Current')}}</th><th>{{t('应用后','After')}}</th></tr></thead>
          <tbody><tr v-for="change in preview.changes" :key="change.key">
            <td>{{change.key==='count'?t('数量','Count'):parameterLabel(change.key,method)}}</td>
            <td>{{change.from}}</td><td>{{change.to}}</td>
          </tr></tbody>
        </table>
        <p v-else class="muted">{{t('生成参数与当前设置一致。','Generation settings already match.')}}</p>
      </template>
      <p v-else class="notice warn">{{t('该模板的参数或生成器配置在当前环境不可用。','Some parameters or generator configurations are unavailable in the current environment.')}}</p>
      <div class="row"><span class="grow"/>
        <button type="button" class="button" @click="visible=false">{{t('取消','Cancel')}}</button>
        <button type="button" class="button primary" :disabled="!preview?.changes.length" @click="apply">{{t('应用生成参数','Apply generation settings')}}</button>
      </div>
    </div>
  </ElDialog>
</template>
