<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import { api } from '../api'
import type { Catalog, Settings } from '../api/types'
import { capabilities, config, connected, create, environment, report } from '../stores/workspace'
import { label, num, t } from '../locales'
import Icon from '../components/Icon.vue'
import MethodMenu from '../components/MethodMenu.vue'
import { categories, methodByKey, methodTitle, orderedFields, templateMethod } from '../components/methods'
import { displayValue, parameterLabel, quantityName } from '../components/parameterText'
import { seedValues } from '../components/seed'
import { namedProfile } from '../components/modelProfiles'

const selected = ref('all')
const search = ref('')
const catalog = shallowRef<Catalog>()
onMounted(async () => {
  if (!connected.value || !capabilities.value?.features?.includes('generator_forms')) return
  try { catalog.value = await api<Catalog>('/environments/' + environment.value + '/generators') }
  catch (error) { report(error) }
})

function describe(name: string, settings: Settings) {
  const profiles = catalog.value?.profiles ?? capabilities.value?.profiles ?? []
  const key = templateMethod(settings, profiles)
  const method = methodByKey(key)
  const profile = namedProfile(catalog.value?.profiles.filter(p => p.available) ?? [], settings.profile)
  const seed = settings.seed ?? profile?.seed
  const values: Record<string, unknown> = seed ? seedValues(seed) : settings.generation?.parameters ?? profile?.parameters ?? {}
  const keys = orderedFields(key, Object.keys(values))
  const parameters = Object.fromEntries(keys.map(field => [field, values[field]]))
  const tasks = settings.generation?.tasks ?? profile?.tasks ?? []
  const inputs = settings.formulas ?? tasks.map(row => row.generation_mode === 'property'
    ? Object.entries(row.conditions).map(([k,v]) => k + ' ' + (Array.isArray(v) ? v.join(' ') : v)).join(' + ')
    : row.conditions.formula ?? row.conditions.elements?.join(' ') ?? row.task_id)
  const compact = [
    t(...methodTitle(key)), inputs.slice(0,2).join(', ') + (inputs.length > 2 ? '…' : ''),
    ...Object.entries(parameters).filter(([,v]) => v != null).slice(0,2).map(([field,value]) => parameterLabel(field,key) + ' ' + displayValue(value)),
    (settings.replay ? t('候选上限','Candidate limit') : method ? quantityName(method.name, !!tasks.length) : t('数量','Count'))
      + ' ' + num(settings.options.num_structures),
  ].filter(Boolean).join(' · ')
  const terms = [name, ...methodTitle(key), ...(method ? categories[method.group] : []),
    method?.name, settings.generation?.model_id, settings.profile, ...inputs, compact].join(' ').toLowerCase()
  return { name, settings, key, seed, parameters, inputs, compact, terms }
}
const items = computed(() => Object.entries(config.value?.templates ?? {}).map(([name,s]) => describe(name,s)))
const counts = computed(() => {
  const totals: Record<string,number> = { all: items.value.length }
  for (const item of items.value) totals[item.key] = (totals[item.key] ?? 0) + 1
  return totals
})
const shown = computed(() => items.value.filter(item =>
  (selected.value === 'all' || item.key === selected.value) && item.terms.includes(search.value.trim().toLowerCase())))

async function remove(name: string) {
  if (!config.value || !confirm(t('删除参数模板？', 'Delete template?') + ' ' + name)) return
  try {
    config.value.templates = await api('/templates', { name, value: null })
    if (!counts.value[selected.value]) selected.value = 'all'
  } catch (error) { report(error) }
}
</script>
<template>
  <div class="card template-library">
    <div class="card-head wrap">
      <MethodMenu :selected="selected" :counts="counts" @select="selected=$event"/>
      <small>{{shown.length}}</small>
      <span class="grow"/>
      <label class="input-icon"><Icon name="search" :size="16"/>
        <input type="search" v-model="search" :aria-label="t('搜索模板','Search templates')" :placeholder="t('搜索模板、方法或体系','Search name, method or input')">
      </label>
      <button class="button primary" @click="create(undefined, selected)" :disabled="!connected">
        <Icon name="plus"/>{{t('新建模板','New template')}}
      </button>
    </div>
    <section class="template-list">
      <div class="empty" v-if="!shown.length">
        <Icon name="templates" :size="36"/>
        {{search ? t('没有匹配的模板。','No matching templates.') : t('在新建实验页使用“保存为模板”来复用计算参数。','Use Save template in New experiment to reuse settings.')}}
      </div>
      <div class="template-entry" v-for="item in shown" :key="item.name">
        <details>
          <summary>
            <Icon name="arrow" :size="16"/>
            <span><strong>{{item.name}}</strong><small>{{item.compact}}</small></span>
          </summary>
          <div class="template-data">
            <h3>{{t('生成条件','Generation settings')}}</h3>
            <dl>
              <template v-if="item.inputs.length"><dt>{{t('研究体系 / 任务','Systems / tasks')}}</dt><dd>{{item.inputs.join(' · ')}}</dd></template>
              <template v-if="item.settings.generation?.model_id"><dt>{{t('官方模型','Official model')}}</dt><dd>{{item.settings.generation.model_id}}</dd></template>
              <template v-if="item.settings.profile"><dt>{{t('生成器配置','Generator configuration')}}</dt><dd>{{item.settings.profile}}</dd></template>
              <template v-if="item.settings.replay"><dt>{{label('replay')}}</dt><dd>{{item.settings.replay}}</dd></template>
              <template v-for="(value,key) in item.parameters" :key="key">
                <dt>{{parameterLabel(String(key),item.key)}}</dt><dd>{{displayValue(value)}}</dd>
              </template>
            </dl>
            <details v-if="item.seed"><summary>{{parameterLabel('raw-seed')}}</summary><pre class="code">{{item.seed}}</pre></details>
            <h3>{{t('弛豫与资源','Relaxation & resources')}}</h3>
            <dl>
              <dt>{{t('结构弛豫','Relaxation')}}</dt><dd>{{item.settings.relaxation.backend || t('只生成','Generation only')}}</dd>
              <dt>{{t('并发上限','Peak tasks')}}</dt><dd>{{item.settings.workers ?? '—'}}</dd>
              <dt>{{t('执行方式','Execution')}}</dt><dd>{{item.settings.slurm?'Slurm':t('直接计算','Direct execution')}}</dd>
            </dl>
            <details><summary>{{t('完整设置','All settings')}}</summary><pre class="code">{{JSON.stringify(item.settings,null,2)}}</pre></details>
          </div>
        </details>
        <div class="actions">
          <button class="button small" :disabled="!connected" @click="create(item.settings)">{{t('使用副本','Use copy')}}</button>
          <button class="icon" :title="t('移除','Remove')" :aria-label="t('移除','Remove')+' '+item.name" @click="remove(item.name)"><Icon name="trash" :size="16"/></button>
        </div>
      </div>
    </section>
  </div>
</template>
