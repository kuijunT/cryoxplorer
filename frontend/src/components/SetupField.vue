<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import { t } from '../locales'
import type { FieldGuide, FieldIssue } from './setupGuides'

defineOptions({ inheritAttrs: false })
const props = defineProps<{ name: string; guide: FieldGuide; issue?: FieldIssue; wide?: boolean; openDetails?: boolean }>()
const value = defineModel<string>()
const id = useId()
const input = ref<HTMLInputElement>()
const error = computed(() => props.issue?.key === props.name ? props.issue.message : '')
const badge = computed(() => ({
  auto: t('自动识别', 'Auto-detect'),
  required: t('必填', 'Required'), optional: t('可选', 'Optional'),
  prepare: t('需要提前准备', 'Prepare in advance'), create: t('安装时创建', 'Created during setup'),
})[props.guide.tag])

// A missing file may be inside the collapsed TCSP overrides, even when none were supplied.
watch(() => props.issue, () => {
  if (!error.value || !input.value) return
  const parent = input.value.closest('details')
  if (parent) parent.open = true
  input.value.focus({ preventScroll: true })
  input.value.scrollIntoView({ block: 'center' })
}, { flush: 'post' })
</script>

<template>
  <div class="setup-field" :class="{ 'full-field': wide }">
    <div class="field-heading">
      <label :for="id">{{guide.label}}</label>
      <span :id="id+'-tag'" class="field-tag" :class="guide.tag">{{badge}}</span>
    </div>
    <input ref="input" v-bind="$attrs" :id="id" :name="name" v-model.trim="value"
      :placeholder="t('例如 ', 'e.g. ') + guide.example" :required="guide.tag !== 'optional' && guide.tag !== 'auto'"
      :aria-invalid="!!error" :aria-describedby="id+'-tag '+id+'-help'+(error?' '+id+'-error':'')">
    <small :id="id+'-help'">{{guide.hint}}</small>
    <div v-if="error" :id="id+'-error'" role="alert" class="field-problem">{{error}}</div>
    <details v-if="guide.details" class="field-details" :open="openDetails">
      <summary>{{guide.details.title}}</summary>
      <div class="field-checklist">
        <b>{{guide.details.file?t('应填写的文件路径示例','Example file path to enter'):t('应填写的目录示例','Example folder to enter')}}</b>
        <code>{{guide.example}}</code>
        <ol v-if="guide.details.steps"><li v-for="step in guide.details.steps" :key="step">{{step}}</li></ol>
        <p>{{guide.details.explain}}</p>
        <b v-if="guide.details.files && !guide.details.file">{{t('以下内容仅供核对，无需填入输入框','Check these items inside the folder. Do not enter them above.')}}</b>
        <pre v-if="guide.details.files">{{guide.details.files}}</pre>
      </div>
    </details>
  </div>
</template>
