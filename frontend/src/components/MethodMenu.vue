<script setup lang="ts">
import { computed } from 'vue'
import { ElDropdown, ElDropdownItem, ElDropdownMenu } from 'element-plus'
import { generatorNames } from '../stores/setup'
import { t } from '../locales'
import { categories, keyOf, methodByKey, methods, methodTitle } from './methods'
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
const method = computed(() => methodByKey(props.selected))
const rows = computed(() => Object.entries(categories).map(([key, title]) => ({
  key, title, items: methods.filter(m => m.group === key && (!props.supported || props.supported.includes(keyOf(m)))),
})).filter(group => group.items.length))
const extra = computed(() => props.counts
  ? ['replay', 'stage', 'unknown'].filter(key => props.counts?.[key])
  : props.replay ? ['replay'] : [])
</script>

<template>
  <ElDropdown class="method-menu" trigger="click" placement="bottom-start" :persistent="false"
    :disabled="disabled" :max-height="'min(62dvh, 560px)'" popper-class="method-popover" @command="emit('select', $event)">
    <button type="button" class="method-picker button" :disabled="disabled" data-test="method-picker">
      <strong v-if="method" class="generator-name">{{generatorNames[method.name]}}</strong>
      <span data-test="method-name">{{selected === 'all' ? t('全部模板','All templates') : t(...methodTitle(selected)).split(' · ')[0]}}</span>
      <Icon name="down" :size="15"/>
    </button>
    <template #dropdown>
      <ElDropdownMenu class="method-tree" :aria-label="t('生成方法','Generation method')">
        <ElDropdownItem v-if="counts" command="all" class="method-link" :class="{chosen:selected==='all'}">
          {{t('全部模板','All templates')}}<small>{{counts.all}}</small>
        </ElDropdownItem>
        <template v-for="group in rows" :key="group.key">
          <li class="method-group-title" role="presentation">{{t(...group.title)}}</li>
          <ElDropdownItem v-for="item in group.items" :key="keyOf(item)" :command="keyOf(item)"
            class="method-link" :class="{chosen:selected===keyOf(item)}" :data-test="'method-'+keyOf(item)">
            <span>{{generatorNames[item.name]}} · {{t(...item.title).split(' · ')[0]}}</span>
            <small v-if="counts">{{counts[keyOf(item)]||0}}</small>
            <span v-else-if="warnings?.[keyOf(item)]" class="method-warning" :title="warnings[keyOf(item)]"
              role="img" :aria-label="warnings[keyOf(item)]"><Icon name="alert" :size="14"/></span>
            <Icon v-if="selected===keyOf(item)" name="check" :size="15"/>
          </ElDropdownItem>
        </template>
        <ElDropdownItem v-for="(key,index) in extra" :key="key" :command="key" :divided="!index"
          class="method-link" :class="{chosen:selected===key}" :data-test="'method-'+key">
          {{t(...methodTitle(key))}}<small v-if="counts">{{counts[key]}}</small>
        </ElDropdownItem>
      </ElDropdownMenu>
    </template>
  </ElDropdown>
</template>
