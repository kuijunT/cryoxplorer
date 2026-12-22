<script setup lang="ts">
import { ElDropdown, ElDropdownItem, ElDropdownMenu } from 'element-plus'
import type { Experiment } from '../api/types'
import { label, t } from '../locales'
import { canRecycle, connected, create, openExperiment } from '../stores/workspace'
import Icon from './Icon.vue'

const props = defineProps<{ run: Experiment; detail?: boolean }>()
const emit = defineEmits<{ trash: [Experiment]; action: ['reset' | 'forget'] }>()
function command(key: string) {
  const run = props.run
  if (key === 'trash' && canRecycle(run)) emit('trash', run)
  else if (key === 'reset' || key === 'forget') emit('action', key)
  else if (key === 'copy' && run.settings) create(run.settings)
  else if (key === 'open') openExperiment(run.id)
}
</script>
<template>
  <ElDropdown trigger="click" placement="bottom-end" @command="command">
    <button class="icon run-menu" :aria-label="t('实验操作','Experiment actions')+' · '+run.name" @click.stop>⋯</button>
    <template #dropdown>
      <ElDropdownMenu>
        <ElDropdownItem v-if="!detail" command="open"><Icon name="folder" :size="15"/>{{label('detail')}}</ElDropdownItem>
        <ElDropdownItem v-if="!detail && run.settings" command="copy" :disabled="!connected"><Icon name="copy" :size="15"/>{{t('复制实验','Copy experiment')}}</ElDropdownItem>
        <ElDropdownItem v-if="detail && run.environment!=='demo'" command="reset" :disabled="!connected">{{t('重建索引','Reindex')}}</ElDropdownItem>
        <ElDropdownItem v-if="detail" command="forget">{{t('移除本机登记','Forget locally')}}</ElDropdownItem>
        <ElDropdownItem command="trash" divided :disabled="!canRecycle(run)">
          <span class="row remove-item"><Icon name="trash" :size="15"/>{{label('moveToBin')}}</span>
        </ElDropdownItem>
      </ElDropdownMenu>
    </template>
  </ElDropdown>
</template>
