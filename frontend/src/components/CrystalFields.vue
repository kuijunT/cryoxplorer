<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Generation, Lattice, PairDistance, Sites, SymmetryOptions } from '../api/types'
import { t } from '../locales'

const props = defineProps<{ field: string; options?: SymmetryOptions }>()
const params = defineModel<Generation['parameters']>({ required: true })
const axes = ['a','b','c','alpha','beta','gamma'] as const
const lattice = computed(() => params.value.lattice as Lattice | null)
const visible = computed(() => props.options?.sites ?? [])
const sites = ref(Object.entries((params.value.sites as Sites) ?? {}).flatMap(([element, entries]) =>
  entries.map(site => ({ element, wyckoff: site.wyckoff, coords: site.coords ? [...site.coords] : undefined }))))
const pairs = ref(((params.value.element_pairs as PairDistance[]) ?? []).map(pair => ({
  elements: [...pair.elements], distance: pair.distance,
})))

function set(value: Generation['parameters'][string]) {
  params.value = { ...params.value, [props.field]: value }
}
function setLattice(event: Event) {
  set((event.target as HTMLInputElement).checked ? { a: 5.64, b: 5.64, c: 5.64, alpha: 90, beta: 90, gamma: 90 } : null)
}
function axis(key: keyof Lattice, event: Event) {
  const input = event.target as HTMLInputElement
  if (lattice.value) set({ ...lattice.value, [key]: input.value ? input.valueAsNumber : null })
}
function setHall(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  set(value ? Number(value) : null)
}
function toggleCoords(i: number) {
  const row = sites.value[i]
  row.coords = row.coords ? undefined : [0, 0, 0]
}
watch(sites, rows => {
  const grouped: Sites = Object.create(null)
  for (const {element, wyckoff, coords} of rows) {
    const entries = grouped[element] ??= []
    entries.push({ wyckoff, ...(coords ? {coords: [...coords]} : {}) })
  }
  set(rows.length ? grouped : null)
}, { deep: true })
watch(pairs, rows => set(rows.length ? rows.map(p => ({ ...p, elements: [...p.elements] })) : null), { deep: true })
</script>

<template>
  <div v-if="field==='hall_number'" class="stack crystal-control">
    <select id="control-hall_number" data-test="param-hall_number" :value="params.hall_number??''" @change="setHall">
      <option value="">{{t('默认 Hall 设置','Default Hall setting')}} {{options?.default_hall}}</option>
      <option v-if="params.hall_number && !options?.halls.some(h=>h.number===params.hall_number)" :value="params.hall_number" disabled>
        {{params.hall_number}} · {{t('待核对','Check setting')}}
      </option>
      <option v-for="item in options?.halls" :key="item.number" :value="item.number">{{item.number}} · {{item.symbol}}</option>
    </select>
  </div>
  <div v-else-if="field==='conventional'" class="row wrap crystal-control">
    <label class="inline"><input type="radio" id="control-conventional" data-test="param-conventional" name="conventional"
      :checked="params.conventional!==false" @change="set(true)">{{t('常规胞计量','Conventional cell counts')}}</label>
    <label class="inline"><input type="radio" name="conventional" data-test="param-primitive"
      :checked="params.conventional===false" @change="set(false)">{{t('原胞计量','Primitive cell counts')}}</label>
    <small v-if="params.conventional===false && options">{{t('换算为常规胞 × ','Conventional cell multiplier × ')}}{{options.cell_multiplier}}</small>
  </div>
  <div v-else-if="field==='lattice'" class="stack crystal-control">
    <label class="inline"><input id="control-lattice" type="checkbox" data-test="param-lattice" :checked="!!lattice" @change="setLattice">
      {{t('固定晶格，停用随机体积缩放 factor','Fix lattice and disable random volume scaling (factor)')}}</label>
    <div v-if="lattice" class="crystal-grid">
      <label v-for="(key,i) in axes" :key="key">{{['a','b','c','α','β','γ'][i]}} ({{i<3?'Å':'°'}})
        <input required :data-test="'lattice-'+key" type="number" min="0" :max="i>=3?180:undefined" step="any" :value="lattice[key]"
          :class="{invalid:lattice[key]<=0 || (i>=3 && lattice[key]>=180)}" @input="axis(key,$event)">
      </label>
    </div>
  </div>
  <div v-else-if="field==='sites'" class="stack crystal-control">
    <small>{{t('可指定部分或全部位点。坐标为代表点的分数坐标，未分配的原子由 PyXtal 放置。',
      'Specify some or all sites. Coordinates are fractional representatives. PyXtal places any remaining atoms.')}}</small>
    <div v-for="(row,i) in sites" :key="i" class="stack site-row">
      <div class="crystal-row">
        <label>{{t('元素','Element')}}<input required v-model.trim="row.element" pattern="[A-Z][a-z]?" maxlength="2" placeholder="Na" data-test="site-element"></label>
        <label>{{t('位点 · 多重性 · 代表坐标','Site · multiplicity · representative')}}
          <select v-model="row.wyckoff" required data-test="site-wyckoff" :class="{invalid:!!row.wyckoff && !visible.some(s=>s.label===row.wyckoff)}">
            <option value="" disabled>{{t('选择位点','Choose a site')}}</option>
            <option v-if="row.wyckoff && !visible.some(s=>s.label===row.wyckoff)" disabled :value="row.wyckoff">{{row.wyckoff}}</option>
            <option v-for="s in visible" :key="s.label" :value="s.label">{{s.label}} · {{s.multiplicity}} · {{s.representative}}</option>
          </select>
        </label>
        <label class="inline"><input type="checkbox" :checked="!!row.coords" data-test="site-coords" @change="toggleCoords(i)">{{t('指定坐标','Set coordinates')}}</label>
        <button class="button small" type="button" @click="sites.splice(i,1)">{{t('移除','Remove')}}</button>
      </div>
      <div v-if="row.coords" class="crystal-grid">
        <label v-for="(xyz,j) in ['x','y','z']" :key="xyz">{{xyz}}
          <input type="number" step="any" required v-model.number="row.coords[j]" :data-test="'site-'+xyz">
        </label>
      </div>
    </div>
    <div><button type="button" class="button small" id="control-sites" data-test="add-site"
      @click="sites.push({element:'',wyckoff:'',coords:undefined})">{{t('添加 Wyckoff 位点','Add Wyckoff site')}}</button></div>
  </div>
  <div v-else class="stack crystal-control">
    <small>{{t('自定义元素对的最小间距，其他元素对使用 t_factor。','Set minimum pair distances. Other pairs use t_factor.')}}</small>
    <div v-for="(row,i) in pairs" :key="i" class="crystal-row pair-distance">
      <label v-for="j in [0,1]" :key="j">{{t('元素','Element')}} {{j+1}}
        <input required v-model.trim="row.elements[j]" pattern="[A-Z][a-z]?" maxlength="2" :data-test="'pair-'+j">
      </label>
      <label>{{t('最小距离','Minimum distance')}} (Å)
        <input type="number" step="any" min="0" required :class="{invalid:row.distance<=0}" v-model.number="row.distance" data-test="pair-distance">
      </label>
      <button class="button small" type="button" @click="pairs.splice(i,1)">{{t('移除','Remove')}}</button>
    </div>
    <div><button id="control-element_pairs" class="button small" type="button" data-test="add-distance"
      @click="pairs.push({elements:['',''],distance:2.4})">{{t('添加元素对','Add element pair')}}</button></div>
  </div>
</template>
