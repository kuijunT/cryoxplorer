<script setup lang="ts">
import { computed, ref } from 'vue'
import { t } from '../locales'
import { report } from '../stores/workspace'
import { changeSeed, mergeSeed, minsep, parseSeed, systems, validPairs, validValue, type Key, type SeedDraft } from './seed'
import { parameterHelp } from './parameterText'
import ParameterGroups from './ParameterGroups.vue'
import Icon from './Icon.vue'

type Symmetry = SeedDraft['symmetry']
const seed = defineModel<string>({ required: true })
const props = defineProps<{ defaults: string; extended: boolean; draft?: SeedDraft; formulas: string[] }>()
const groups = ref<InstanceType<typeof ParameterGroups>>()
const parsed = computed(() => parseSeed(seed.value))
const original = computed(() => parseSeed(props.defaults))
const edits = ref<SeedDraft['edits']>({ ...props.draft?.edits })
const pairs = ref((props.draft?.pairs ?? parsed.value.pairs).map(pair => ({ ...pair })))
const symmetry = ref<Symmetry>(props.draft?.symmetry ?? selectedSymmetry())
const fields = computed(() => ['NFORM', 'SYMMETRY', 'MINSEP', 'VARVOL', 'SLACK', 'COMPACT',
  ...(props.extended ? ['SYSTEM', 'element_pairs'] : []), 'raw-seed'])
const systemNames = computed(() => [
  t('三斜','Triclinic'), t('单斜','Monoclinic'), t('正交','Orthorhombic'), t('四方','Tetragonal'),
  t('菱方','Rhombohedral'), t('六方','Hexagonal'), t('立方','Cubic'),
])
const symmetryLocked = computed(() => parsed.value.blocked.has('SYMMOPS') || (!props.extended && !!parsed.value.values.SYMMNO))
const minsepLocked = computed(() => parsed.value.blocked.has('MINSEP') || (!props.extended && !!pairs.value.length))
const issues = computed(() => {
  const invalid: string[] = []
  for (const [key, value] of Object.entries(edits.value)) {
    if (value && !validValue(key as Key, value)) invalid.push(key)
  }
  if (symmetry.value && !valueOf(symmetry.value)) invalid.push(symmetry.value)
  if (pairs.value.length && (!valueOf('MINSEP') || !validPairs(pairs.value))) invalid.push('element_pairs')
  return invalid
})
const changed = computed(() => fields.value.filter(field => {
  if (field === 'raw-seed') return JSON.stringify(parsed.value.unknown) !== JSON.stringify(original.value.unknown)
  if (field === 'SYMMETRY') return (['SYMMNO','SYMMOPS'] as const).some(k => parsed.value.values[k] !== original.value.values[k])
  if (field === 'element_pairs') return JSON.stringify(pairs.value) !== JSON.stringify(original.value.pairs)
  return valueOf(field as Key) !== (original.value.values[field as Key] ?? '')
}))

function selectedSymmetry(source = parsed.value): Symmetry {
  return source.values.SYMMNO ? 'SYMMNO' : source.values.SYMMOPS ? 'SYMMOPS' : ''
}
function valueOf(key: Key) {
  return edits.value[key] ?? parsed.value.values[key] ?? ''
}
function edit(key: Key, value: string) {
  edits.value[key] = value
  if (value && !validValue(key, value)) return
  if (key === 'MINSEP') {
    if (pairs.value.length && (!value || !validPairs(pairs.value))) return
    value = minsep(value, pairs.value)
  }
  seed.value = changeSeed(seed.value, key, value)
}
function setSymmetry(select: HTMLSelectElement) {
  const previous = symmetry.value
  const next = select.value as Symmetry
  if (previous && valueOf(previous) && !confirm(t('将替换以下对称性指令，是否继续？','Replace this symmetry directive?') +
    '\n#' + previous + '=' + valueOf(previous))) {
    select.value = previous
    return
  }
  if (previous) edit(previous, '')
  symmetry.value = next
}
function updatePairs() {
  edit('MINSEP', valueOf('MINSEP'))
}
function reset(value: string) {
  seed.value = value
  edits.value = {}
  const source = parseSeed(value)
  pairs.value = source.pairs
  symmetry.value = selectedSymmetry(source)
}
function snapshot(): SeedDraft | undefined {
  if (!issues.value.length) return
  return { edits: { ...edits.value }, pairs: pairs.value.map(p => ({ ...p })), symmetry: symmetry.value }
}

function resetValues() {
  reset(mergeSeed(seed.value, props.defaults, props.formulas, props.extended).text)
}

function validate() {
  const first = issues.value[0]
  if (!first && seed.value.trim()) return true
  const key = first?.startsWith('SYMM') ? 'SYMMETRY' : first
  groups.value?.reveal(key)
  const input = document.getElementById('control-' + (key || 'raw-seed'))
  const control = key === 'SYMMETRY' ? document.querySelector<HTMLInputElement>('.symmetry-control input') : input
  control?.focus()
  return false
}
async function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  try {
    if (file.size > 262144) throw Error(t('种子文件上限为 256 KiB','Maximum seed size is 256 KiB'))
    reset(new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer()))
  } catch (error) { report(error) }
  finally { input.value = '' }
}
defineExpose({ issues, validate, snapshot })
</script>

<template>
  <p v-if="parsed.unknown.length || parsed.blocked.size" class="notice warn">
    {{t('已保留额外、重复或复杂指令。请展开更多参数，在种子原文中核对。化学式按当前体系写入。','Extra, duplicate or complex directives are preserved. Check the seed source under More parameters. Formulas follow the current inputs.')}}
  </p>
  <ParameterGroups ref="groups" method="airss.formula" :fields="fields" :changed="changed" @reset="resetValues">
    <template #default="{field}">
      <template v-if="field==='raw-seed'">
        <div class="row wrap">
          <label class="button small"><Icon name="upload" :size="15"/> {{t('导入','Import')}} .cell<input hidden type="file" accept=".cell" @change="upload"></label>
          <small>{{parameterHelp(field)}}</small>
        </div>
        <textarea id="control-raw-seed" class="mono" :value="seed" rows="7"
          @input="reset(($event.target as HTMLTextAreaElement).value)"></textarea>
      </template>
      <template v-else-if="field==='SYMMETRY'">
        <div class="symmetry-control">
          <select id="control-SYMMETRY" :value="symmetry" :disabled="symmetryLocked" @change="setSymmetry($event.target as HTMLSelectElement)">
            <option value="">{{t('不额外指定','No extra constraint')}}</option>
            <option value="SYMMOPS">{{t('按对称操作数','Operation count')}}</option>
            <option v-if="extended||symmetry==='SYMMNO'" value="SYMMNO">{{t('按空间群编号','Space group number')}}</option>
          </select>
          <input v-if="symmetry" :aria-label="symmetry" :value="valueOf(symmetry)" :disabled="symmetryLocked"
            :placeholder="symmetry==='SYMMNO'?'1–230':'1–4'" :class="{invalid:issues.includes(symmetry)}"
            @input="edit(symmetry as Key, ($event.target as HTMLInputElement).value)">
        </div>
        <small v-if="symmetryLocked">{{t('请编辑原文中的对称性指令。','Edit symmetry in the seed source.')}}</small>
        <small v-else-if="symmetry" :title="symmetry">{{parameterHelp(symmetry)}}</small>
      </template>
      <template v-else-if="field==='element_pairs'">
        <div class="row wrap">
          <button id="control-element_pairs" :aria-label="t('添加规则','Add rule')" type="button" class="button small" :disabled="minsepLocked"
            @click="pairs.push({first:'',second:'',distance:''})"><Icon name="plus" :size="14"/>{{t('添加规则','Add rule')}}</button>
          <small>{{t('先填写默认最小间距，再指定元素对的间距。','Set a default minimum separation before specifying pairs.')}}</small>
        </div>
        <div class="pair-edit" v-for="(item,i) in pairs" :key="i">
          <input :aria-label="t('元素一','First element')+' '+(i+1)" v-model.trim="item.first" @input="updatePairs" placeholder="Na" maxlength="2" required>
          <span>–</span>
          <input :aria-label="t('元素二','Second element')+' '+(i+1)" v-model.trim="item.second" @input="updatePairs" placeholder="Cl" maxlength="2" required>
          <input :aria-label="t('间距','Separation')+' '+(i+1)" v-model.trim="item.distance" @input="updatePairs" placeholder="Å" required>
          <button type="button" class="button small" @click="pairs.splice(i,1);updatePairs()">{{t('移除','Remove')}}</button>
        </div>
        <small v-if="issues.includes(field)" class="error-text">{{t('请核对默认间距、元素和正数距离。元素对不能重复。','Check the default, elements and positive distances. Each pair must be unique.')}}</small>
      </template>
      <template v-else>
        <input v-if="field==='COMPACT'" type="checkbox" id="control-COMPACT" :checked="!!valueOf('COMPACT')"
          :disabled="parsed.blocked.has('COMPACT')" @change="edit('COMPACT', ($event.target as HTMLInputElement).checked?'true':'')">
        <select v-else-if="field==='SYSTEM'" id="control-SYSTEM" :value="valueOf('SYSTEM')" :disabled="parsed.blocked.has('SYSTEM')"
          @change="edit('SYSTEM', ($event.target as HTMLSelectElement).value)">
          <option value="">{{t('自动','Automatic')}}</option>
          <option v-for="(s,i) in systems" :key="s" :value="s">{{systemNames[i]}}</option>
        </select>
        <input v-else :id="'control-'+field" :aria-label="field" :value="valueOf(field as Key)"
          :disabled="parsed.blocked.has(field as Key) || field==='MINSEP' && minsepLocked"
          :class="{invalid:issues.includes(field)}" :placeholder="t('可选','Optional')"
          @input="edit(field as Key, ($event.target as HTMLInputElement).value)">
        <small :title="field">{{issues.includes(field)?t('数值或范围无效','Invalid value or range'):parameterHelp(field)}}</small>
      </template>
    </template>
  </ParameterGroups>
</template>
