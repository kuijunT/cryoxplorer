<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { t } from '../locales'
import { config, report, savePins } from '../stores/workspace'
import { methodByKey } from './methods'
import { parameterLabel } from './parameterText'
import Icon from './Icon.vue'

const props = defineProps<{
  method: string
  fields: string[]
  changed: string[]
  required?: string[]
}>()
defineEmits<{ reset: [] }>()
const saved = computed(() => config.value?.settings.pinned?.[props.method])
const pinned = computed(() => saved.value ?? methodByKey(props.method)?.pins ?? [])
const optional = computed(() => props.fields.filter(key => !props.required?.includes(key)))
const usual = computed(() => [...(props.required ?? []), ...optional.value.filter(key => pinned.value.includes(key))])
const more = computed(() => optional.value.filter(key => !pinned.value.includes(key)))
const modified = computed(() => more.value.filter(key => props.changed.includes(key)).length)
const busy = ref(false)
const root = ref<HTMLElement>()

function reveal(key?: string) {
  const panel = root.value?.querySelector('details')
  if (panel && (!key || more.value.includes(key))) panel.open = true
}
function revealInvalid(event: Event) {
  if ((event.target as HTMLElement).closest('.parameter-more')) reveal()
}
async function pin(key?: string) {
  if (busy.value) return
  busy.value = true
  try {
    const updated = new Set(pinned.value)
    if (key) {
      if (updated.has(key)) updated.delete(key)
      else updated.add(key)
    }
    await savePins(props.method, key ? [...updated] : undefined)
    if (key && !updated.has(key)) reveal(key)
  } catch (error) { report(error) }
  finally { busy.value = false }
  await nextTick()
  if (key) root.value?.querySelector<HTMLButtonElement>('[data-pin="' + key + '"]')?.focus({ preventScroll: true })
}
defineExpose({ reveal })
</script>

<template>
  <section class="parameter-groups" ref="root" @invalid.capture="revealInvalid">
    <div class="row wrap parameter-heading">
      <h3>{{t('常用参数','Common parameters')}}</h3>
      <span class="grow"/>
      <button type="button" class="link" :disabled="busy || !saved" @click="pin()">{{t('恢复默认布局','Reset layout')}}</button>
      <button type="button" class="link" @click="$emit('reset')">{{t('恢复参数默认值','Reset values')}}</button>
    </div>
    <p v-if="!usual.length && !required?.length" class="muted">{{t('展开更多参数，点击星号将常用项固定在这里。','Open more parameters and star a field to pin it here.')}}</p>
    <template v-for="(keys, i) in [usual, more]" :key="i">
      <component :is="i ? 'details' : 'div'" v-if="keys.length" :class="{'parameter-more': i}">
        <summary v-if="i">
          <Icon name="arrow" :size="15"/>{{t('更多参数','More parameters')}}
          <span class="grow"/><small v-if="modified">{{t('已修改','Modified')}} {{modified}} {{t('项','')}}</small>
        </summary>
        <div class="fields parameter-grid" :class="{'three-fields': keys.length === 3 && !keys.includes('element_pairs')}" v-if="keys.length">
          <div v-for="key in keys" :key="key" class="parameter-field" :class="{'wide-field':key==='element_pairs' || key==='raw-seed'}">
            <div class="row field-title">
              <label :for="'control-'+key">{{parameterLabel(key)}}</label>
              <button v-if="!required?.includes(key)" type="button" class="pin" :disabled="busy" :aria-pressed="!i" :data-pin="key"
                :title="i?t('固定到常用参数','Pin to common parameters'):t('移到更多参数','Move to more parameters')"
                :aria-label="(i?t('固定','Pin'):t('取消固定','Unpin'))+' '+parameterLabel(key)" @click="pin(key)">
                <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" :fill="i?'none':'currentColor'" stroke="currentColor" stroke-linejoin="round" stroke-width="1.7">
                  <path d="M12 2.8l2.85 5.78 6.38.93-4.61 4.49 1.09 6.35L12 17.36l-5.71 2.99L7.38 14 2.77 9.51l6.38-.93Z"/>
                </svg>
              </button>
            </div>
            <slot :field="key"/>
          </div>
        </div>
        <slot v-if="!i" name="preview"/>
      </component>
    </template>
  </section>
</template>
