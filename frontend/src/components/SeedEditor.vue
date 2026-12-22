<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { t } from '../locales'
import { report } from '../stores/workspace'
import { changeSeed, mergeSeed, minsep, parseSeed, systems, validPairs, validValue, type Key, type SeedDraft } from './seed'
import CellEditor from './CellEditor.vue'
import ParameterGroups from './ParameterGroups.vue'
import Icon from './Icon.vue'

const seed = defineModel<string>({ required: true })
const props = defineProps<{ defaults: string; fields: string[]; draft?: SeedDraft; formulas: string[] }>()
const groups = ref<InstanceType<typeof ParameterGroups>>()
const parsed = computed(() => parseSeed(seed.value))
const original = computed(() => parseSeed(props.defaults))
const edits = ref<SeedDraft['edits']>({ ...props.draft?.edits })
const pairs = ref((props.draft?.pairs ?? parsed.value.pairs).map(pair => ({ ...pair })))
const automatic = ref(!!parsed.value.values.AUTOSLACK)
const manualSlack = ref(props.draft?.manualSlack)
const systemNames = computed(() => [
  t('三斜','Triclinic'), t('单斜','Monoclinic'), t('正交','Orthorhombic'), t('四方','Tetragonal'),
  t('菱方','Rhombohedral'), t('六方','Hexagonal'), t('立方','Cubic'),
])
const volumeFixed = computed(() => !!valueOf('VARVOL') || parsed.value.blocked.has('VARVOL')
  || /^\s*(?:#TARGVOL\b|%BLOCK\s+LATTICE_)/im.test(seed.value))
const manualInputs = computed(() => {
  if (new Set(props.formulas).size < 2) return []
  return ['MINSEP', 'VARVOL', 'TARGVOL'].filter(key => new RegExp('^\\s*#'+key+'\\s*=', 'im').test(seed.value))
})
const hints = computed(() => {
  const result: Record<string, string> = {}
  if (volumeFixed.value) {
    result.PACKING = t('已指定体积，填充率不生效', 'Explicit volume overrides packing')
    if (valueOf('VARVOL')) result.VARVOL = t('手动指定初始参考体积（Å³）', 'Manual reference volume (Å³)')
    else result.VARVOL = t('请核对模板中的体积设置', 'Check volume in the template')
  }
  if (automatic.value) {
    result.SLACK = t('已启用自动放宽', 'Automatic reduction is on')
    result.AUTOSLACK = t('自动放宽的起始比例', 'Initial reduction')
  }
  if (valueOf('SYMMNO')) result.SYMMOPS = t('已按 SYMMNO 限定空间群', 'Space groups set by SYMMNO')
  for (const key of parsed.value.blocked) result[key] = t('请在 .cell 模板中核对', 'Review in the .cell template')
  return result
})

function valueOf(key: Key) {
  return edits.value[key] ?? parsed.value.values[key] ?? ''
}
function locked(key: Key) {
  if (parsed.value.blocked.has(key)) return true
  if (key === 'MINSEP') return !props.fields.includes('element_pairs') && !!pairs.value.length
  if (key === 'SYMMOPS') return !props.fields.includes('SYMMNO') && !!valueOf('SYMMNO')
  if (key === 'SLACK') return automatic.value
  if (key === 'PACKING') return volumeFixed.value && !valueOf('PACKING')
  return false
}
function placeholder(key: Key) {
  if (parsed.value.blocked.has(key)) return t('见模板','See .cell')
  if (locked(key)) return '—'
  const defaults = { PACKING: '0.3401', CONS: '0.4', ACONS: '0.5' }
  if (key === 'PACKING' || key === 'CONS' || key === 'ACONS') return t('默认 ', 'Default ') + defaults[key]
  if (key === 'MINSEP' || key === 'VARVOL') return t('自动', 'Auto')
  if (key === 'BREAKAMP') return t('关闭','Off')
  return t('未指定', 'Unset')
}
function invalidMessage(key: Key) {
  if (key === 'SYMMNO') return t('请填写 1–230 的编号或范围，如 62,139,221-230。', 'Use group numbers 1–230, e.g. 62,139,221-230.')
  if (key === 'SYMMOPS') return t('请填写允许的操作数或范围，如 1-4。', 'Use valid operation counts or a range, e.g. 1-4.')
  if (key === 'NFORM') return t('请填写正整数或递增范围，如 1-4。', 'Enter a positive integer or a range, e.g. 1-4.')
  if (key === 'MINSEP') return t('请输入正数或递增范围，如 1.5-2.0。', 'Enter a positive distance or range, e.g. 1.5-2.0.')
  if (key === 'SLACK' || key === 'AUTOSLACK') return t('放宽比例须大于等于 0% 且小于 100%。','Use a percentage from 0 up to, but excluding, 100.')
  if (key === 'PACKING') return '0 < PACKING ≤ 1'
  if (key === 'CONS') return '0 ≤ CONS ≤ 1'
  if (key === 'ACONS') return '0 ≤ ACONS < 1'
  if (key === 'BREAKAMP') return 'BREAKAMP ≥ 0'
  return t('请输入正数。','Enter a positive number.')
}
const errors = computed(() => {
  const messages: Record<string, string> = {}
  if (parsed.value.conflicts.length) {
    messages['raw-seed'] = parsed.value.conflicts.join(', ') +
      t(' 有冲突。请在模板中为每组只保留一项。', ' conflict. Keep one directive per pair in the template.')
  }
  for (const [key, value] of Object.entries(edits.value)) {
    if ((value || key === 'AUTOSLACK' && automatic.value) && !validValue(key as Key, value)) {
      messages[key] = invalidMessage(key as Key)
    }
  }
  if (pairs.value.length && !valueOf('MINSEP')) {
    messages.MINSEP = t('请先设置其余元素对的默认距离或范围。', 'Set the default distance or range for all other pairs.')
  }
  if (!validPairs(pairs.value)) {
    messages.element_pairs = t('请核对元素和距离范围，元素对不能重复。','Check elements and distances. Each pair must be unique.')
  }
  return messages
})
const issues = computed(() => Object.keys(errors.value))
const changed = computed(() => props.fields.filter(field => {
  if (field === 'element_pairs') return JSON.stringify(pairs.value) !== JSON.stringify(original.value.pairs)
  return valueOf(field as Key) !== (original.value.values[field as Key] ?? '')
}))

function edit(key: Key, value: string, replace?: Key) {
  edits.value[key] = value
  if (errors.value[key]) return
  if (key === 'MINSEP') {
    if (!validPairs(pairs.value)) return
    value = minsep(value, pairs.value)
  }
  // A v-model update reaches this child on the next render. Emit both changes atomically.
  if (replace) edits.value[replace] = ''
  const source = replace ? changeSeed(seed.value, replace, '') : seed.value
  seed.value = changeSeed(source, key, value)
}
function inputValue(key: Key, input: HTMLInputElement) {
  const text = input.value.trim()
  const value = key === 'SYMMNO' ? text.replace(/\s*([,-])\s*/g, '$1') : text
  if (value && (key === 'SYMMOPS' || key === 'SYMMNO') && validValue(key, value)) {
    const other = key === 'SYMMNO' ? 'SYMMOPS' : 'SYMMNO'
    if (valueOf(other)) {
      if (!confirm(t('是否替换以下对称性指令？', 'Replace this symmetry directive?') + '\n#' + other + '=' + valueOf(other))) {
        input.value = valueOf(key)
        return
      }
      edit(key, value, other)
      return
    }
  }
  edit(key, value)
}

// Preserve incomplete decimal input and keep fractions, including imported values, in the .cell file.
const percentText = ref(props.draft?.percentText)
function percent(key: 'SLACK' | 'AUTOSLACK') {
  if (percentText.value !== undefined && (key === 'AUTOSLACK') === automatic.value) return percentText.value
  const value = valueOf(key)
  return value && validValue(key, value) ? String(Number((+value * 100).toPrecision(15))) : value
}
function editPercent(key: 'SLACK' | 'AUTOSLACK', value: string) {
  percentText.value = value
  if (!value) edit(key, '')
  else if (/^(?:\d+\.?\d*|\.\d+)$/.test(value)) edit(key, String(Number(value + 'e-2')))
  else edits.value[key] = value + '%'
}
function toggleAuto(enabled: boolean) {
  percentText.value = undefined
  if (enabled) {
    manualSlack.value = valueOf('SLACK')
    automatic.value = true
    edit('AUTOSLACK', manualSlack.value || '0.25', 'SLACK')
  } else {
    automatic.value = false
    edit('SLACK', manualSlack.value ?? original.value.values.SLACK ?? '', 'AUTOSLACK')
    manualSlack.value = undefined
  }
}
async function addPair() {
  pairs.value.push({ first: '', second: '', distance: '' })
  await nextTick()
  document.querySelector<HTMLInputElement>('.pair-edit:last-of-type input')?.focus()
}
function updatePairs() {
  edit('MINSEP', valueOf('MINSEP'))
}
function reset(value: string) {
  seed.value = value
  edits.value = {}
  percentText.value = undefined
  manualSlack.value = undefined
  const source = parseSeed(value)
  pairs.value = source.pairs
  automatic.value = !!source.values.AUTOSLACK
}
function snapshot(): SeedDraft | undefined {
  if (!issues.value.length && manualSlack.value === undefined) return
  return { edits: { ...edits.value }, pairs: pairs.value.map(p => ({ ...p })),
    manualSlack: manualSlack.value, percentText: percentText.value }
}
function resetValues() {
  reset(mergeSeed(seed.value, props.defaults, props.formulas, props.fields).text)
}

function validate() {
  const first = issues.value[0]
  if (!first && seed.value.trim()) return true
  groups.value?.reveal(first || 'raw-seed')
  const input = first === 'element_pairs' ? document.querySelector<HTMLInputElement>('.pair-edit input:invalid') ?? document.querySelector<HTMLInputElement>('.pair-edit input')
    : document.getElementById(first === 'AUTOSLACK' ? 'initial-slack' : 'control-' + (first || 'raw-seed'))
  void nextTick(() => input?.focus())
  return false
}
async function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  try {
    if (file.size > 262144) throw Error(t('模板文件上限为 256 KiB','Maximum template size is 256 KiB'))
    groups.value?.reveal('raw-seed')
    reset(new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer()))
  } catch (error) { report(error) }
  finally { input.value = '' }
}
function revealRaw() { groups.value?.reveal('raw-seed') }
defineExpose({ changed, issues, validate, snapshot, revealRaw })
</script>

<template>
  <p v-if="parsed.unknown.length || parsed.blocked.size" class="notice warn">
    {{t('额外、重复或复杂指令已保留，请在 AIRSS 结构生成模板（.cell）中核对。化学式按当前体系写入。','Check preserved custom, duplicate or complex directives in the AIRSS structure generation template (.cell). Formulas follow the current inputs.')}}
  </p>
  <p v-if="manualInputs.length" class="notice warn" data-test="shared-airss-values">
    {{t('多个体系将共用手动设置的 ', 'All compositions will share the specified ')}}{{manualInputs.join(' / ')}}
    {{t('。如需按组成自动估算，请清空对应设置。', '. Clear these settings for automatic estimates by composition.')}}
  </p>
  <ParameterGroups ref="groups" method="airss.formula" :fields="[...fields,'raw-seed']" :changed="changed"
    :hints="hints" :errors="errors" :has-pairs="!!pairs.length" @reset="resetValues">
    <template #action="{field}">
      <label v-if="field==='raw-seed'" class="button small field-action">
        <Icon name="upload" :size="15"/>{{t('导入','Import')}} .cell
        <input type="file" accept=".cell" @change="upload">
      </label>
      <button v-if="field==='MINSEP' && fields.includes('element_pairs')" type="button" class="link field-action"
        :disabled="locked('MINSEP')" @click="addPair"><Icon name="plus" :size="14"/>{{t('添加元素对','Add element pair')}}</button>
    </template>
    <template #default="{field}">
      <CellEditor v-if="field==='raw-seed'" :text="seed" @edit="reset"/>
      <template v-else-if="field==='element_pairs'">
        <div class="pair-edit" v-for="(item,i) in pairs" :key="i">
          <input :aria-label="t('元素一','First element')+' '+(i+1)" v-model.trim="item.first" @input="updatePairs" placeholder="Na" maxlength="2" required>
          <span>–</span>
          <input :aria-label="t('元素二','Second element')+' '+(i+1)" v-model.trim="item.second" @input="updatePairs" placeholder="Cl" maxlength="2" required>
          <input :aria-label="t('间距','Separation')+' '+(i+1)" v-model.trim="item.distance" @input="updatePairs" placeholder="2.0-2.4" required>
          <span>Å</span>
          <button type="button" class="button small" @click="pairs.splice(i,1);updatePairs()">{{t('移除','Remove')}}</button>
        </div>
        <button id="control-element_pairs" type="button" class="button small" :disabled="locked('MINSEP')" @click="addPair">
          <Icon name="plus" :size="14"/>{{t('添加规则','Add rule')}}
        </button>
      </template>
      <input v-else-if="field==='COMPACT'" type="checkbox" id="control-COMPACT" :checked="!!valueOf('COMPACT')"
        aria-describedby="hint-COMPACT" :disabled="locked('COMPACT')" @change="edit('COMPACT', ($event.target as HTMLInputElement).checked?'true':'')">
      <select v-else-if="field==='SYSTEM'" id="control-SYSTEM" :value="valueOf('SYSTEM')" :disabled="locked('SYSTEM')"
        aria-describedby="hint-SYSTEM" @change="edit('SYSTEM', ($event.target as HTMLSelectElement).value)">
        <option value="">{{t('自动','Auto')}}</option>
        <option v-for="(s,i) in systems" :key="s" :value="s">{{systemNames[i]}}</option>
      </select>
      <template v-else-if="field==='SLACK' || field==='AUTOSLACK'">
        <template v-if="field==='SLACK' || automatic">
          <input :id="field==='SLACK'?'control-SLACK':'initial-slack'" inputmode="decimal" :aria-describedby="'hint-'+field"
            :aria-label="field==='SLACK'?field:t('AUTOSLACK 起始比例','AUTOSLACK initial reduction')"
            :value="percent(field)" :disabled="locked(field)" :aria-invalid="!!errors[field]" :placeholder="placeholder(field)"
            @input="editPercent(field as 'SLACK'|'AUTOSLACK', ($event.target as HTMLInputElement).value)">
          <span class="parameter-unit">%</span>
        </template>
        <input v-if="field==='AUTOSLACK'" type="checkbox" id="control-AUTOSLACK" :checked="automatic"
          aria-describedby="hint-AUTOSLACK" :disabled="locked('AUTOSLACK') || !!errors.SLACK"
          @change="toggleAuto(($event.target as HTMLInputElement).checked)">
      </template>
      <input v-else :id="'control-'+field" :aria-describedby="'hint-'+field" :value="valueOf(field as Key)" :title="valueOf(field as Key)"
        :disabled="locked(field as Key)" :class="{invalid:errors[field]}" :aria-invalid="!!errors[field]" :placeholder="placeholder(field as Key)"
        @input="inputValue(field as Key, $event.target as HTMLInputElement)">
    </template>
  </ParameterGroups>
</template>
