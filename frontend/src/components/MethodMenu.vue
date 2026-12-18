<script setup lang="ts">
import { computed, ref } from 'vue'
import { t } from '../locales'
import { categories, keyOf, methods, methodTitle } from './methods'
import Icon from './Icon.vue'

const props = defineProps<{
  selected: string
  supported?: string[]
  warnings?: Record<string, string>
  counts?: Record<string, number>
  replay?: boolean
  disabled?: boolean
}>()
const emit = defineEmits<{ select: [key: string] }>()
const open = ref(false)
const folded = ref(new Set<string>())
const rows = computed(() => Object.entries(categories).map(([key, title]) => ({
  key, title, items: methods.filter(m => m.group === key && (!props.supported || props.supported.includes(keyOf(m)))),
})).filter(group => group.items.length))
const extra = computed(() => props.counts
  ? ['replay', 'stage', 'unknown'].filter(key => props.counts?.[key])
  : props.replay ? ['replay'] : [])
function choose(key: string) {
  emit('select', key)
  open.value = false
}
function fold(key: string) {
  if (folded.value.has(key)) folded.value.delete(key)
  else folded.value.add(key)
}
</script>

<template>
  <aside class="method-menu" :aria-label="t('算法目录','Method directory')">
    <button type="button" class="method-picker button" :aria-expanded="open" @click="open=!open" data-test="method-picker">
      <Icon name="layers" :size="16"/>
      {{selected === 'all' ? t('全部模板','All templates') : t(...methodTitle(selected))}}
      <span class="grow"/><Icon :name="open?'down':'arrow'" :size="15"/>
    </button>
    <div class="method-tree" :class="{open}">
      <h3>{{t('算法目录','Methods')}}</h3>
      <button v-if="counts" type="button" class="method-link standalone" :aria-pressed="selected==='all'" @click="choose('all')">
        {{t('全部模板','All templates')}}<small>{{counts.all}}</small>
      </button>
      <div v-for="group in rows" :key="group.key" class="method-group">
        <button type="button" class="method-group-title" :aria-expanded="!folded.has(group.key)" @click="fold(group.key)">
          <Icon :name="folded.has(group.key)?'arrow':'down'" :size="15"/>
          {{t(...group.title)}}
          <small v-if="counts">{{group.items.reduce((sum, m) => sum + (counts?.[keyOf(m)] || 0), 0)}}</small>
        </button>
        <div v-show="!folded.has(group.key)">
          <button type="button" v-for="item in group.items" :key="keyOf(item)" class="method-link"
            :data-test="'method-'+keyOf(item)" :disabled="disabled" :aria-pressed="selected===keyOf(item)"
            @click="choose(keyOf(item))">
            <span>{{t(...item.title)}}</span>
            <small v-if="counts">{{counts[keyOf(item)]||0}}</small>
            <span v-else-if="warnings?.[keyOf(item)]" class="method-warning" :title="warnings[keyOf(item)]"
              role="img" :aria-label="warnings[keyOf(item)]"><Icon name="alert" :size="14"/></span>
          </button>
        </div>
      </div>
      <div v-if="extra.length" class="method-extras">
        <button v-for="key in extra" :key="key" type="button" class="method-link standalone" :aria-pressed="selected===key"
          :data-test="'method-'+key" :disabled="disabled" @click="choose(key)">
          {{t(...methodTitle(key))}}<small v-if="counts">{{counts[key]}}</small>
        </button>
      </div>
    </div>
  </aside>
</template>
