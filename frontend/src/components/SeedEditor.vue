<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElSwitch } from 'element-plus'
import { label, t } from '../locales'
import { changeSeed, keys, parseSeed, validValue, type Key } from './seed'
import { report } from '../stores/workspace'
import Icon from './Icon.vue'

const seed = defineModel<string>({ required: true })
const props = defineProps<{ defaults: string }>()
const parsed = computed(() => parseSeed(seed.value))
const edits = ref<Partial<Record<Key, string>>>({})
const original = computed(() => parseSeed(props.defaults).values)
const issues = computed(() => keys.filter(k => edits.value[k] && !validValue(k, edits.value[k]!)))
const details = computed(() => ({
  NFORM: t('每个晶胞包含的化学式单元数，支持范围。', 'Units per cell. Accepts a range.'),
  SYMMOPS: t('构造时允许的对称操作数，支持范围。', 'Allowed symmetry operation counts or range.'),
  SLACK: t('自动确定最小间距时使用的无量纲参数。', 'Dimensionless adjustment for automatic minimum separation.'),
  COMPACT: t('启用 AIRSS 的紧凑晶胞选项。', 'Enable compact-cell generation.'),
  VARVOL: t('可变体积参考值（Å³），按种子组成设置。', 'Reference volume in Å³ for variable-volume generation.'),
  MINSEP: t('统一最小原子间距（Å）。元素对规则在原文中保留。', 'Uniform minimum distance in Å. Pair rules remain in the source.'),
}))
function edit(key: Key, value: string) {
  edits.value[key] = value
  if (!value || validValue(key, value)) seed.value = changeSeed(seed.value, key, value)
}
function reset(value: string) {
  edits.value = {}
  seed.value = value
}
async function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  try {
    if (file.size > 262144) throw Error('Maximum AIRSS seed size: 256 KiB')
    reset(new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer()))
  } catch (error) { report(error) }
  finally { input.value = '' }
}
watch(seed, () => { for (const k of keys) if (parsed.value.blocked.has(k)) delete edits.value[k] })
defineExpose({ issues })
</script>
<template>
  <div class="row wrap">
    <h3>AIRSS · {{ t('共享种子模板','Shared seed') }}</h3><span class="grow"></span>
    <button type="button" class="button small" @click="reset(defaults)">{{ t('恢复默认','Restore defaults') }}</button>
    <label class="button small"><Icon name="upload" :size="15"/> {{ t('导入','Import') }} .cell<input hidden type="file" accept=".cell" @change="upload"></label>
  </div>
  <div class="fields space">
    <label v-for="k in keys" :key="k">
      <span>{{ label(k) }} <code>{{ k }}</code></span>
      <ElSwitch v-if="k==='COMPACT'" :model-value="!!parsed.values.COMPACT" :disabled="parsed.blocked.has(k)"
        @change="v=>edit('COMPACT',v?'true':'')"/>
      <input v-else :value="edits[k] ?? parsed.values[k] ?? ''" :disabled="parsed.blocked.has(k)" :aria-label="k"
        @input="edit(k,($event.target as HTMLInputElement).value)" :class="{invalid:issues.includes(k)}"
        :placeholder="original[k] ? t('默认模板 ','Template ') + original[k] : t('可选','Optional')">
      <small>{{ issues.includes(k) ? t('数值或范围无效','Invalid value or range') : details[k] }}</small>
    </label>
  </div>
  <div class="notice warn" v-if="parsed.unknown.length">
    {{ t('存在额外或重复指令，已保留原文。#FORMULA 由后端按每个体系替换。','Extra or repeated directives retained. The core replaces #FORMULA for each system.') }}
  </div>
  <details class="space" :open="!!parsed.unknown.length">
    <summary>{{ t('查看和编辑种子原文','Inspect and edit seed source') }}</summary>
    <textarea class="mono space" :value="seed" rows="7" @input="reset(($event.target as HTMLTextAreaElement).value)"></textarea>
  </details>
</template>
