<script setup lang="ts">
import { ref } from 'vue'
import { ElDialog, ElMessage } from 'element-plus'
import { api } from '../api'
import type { Experiment } from '../api/types'
import { label, t } from '../locales'
import { canRecycle, environment, loadList, report } from '../stores/workspace'

const targets = defineModel<Experiment[]>({ required: true })
const emit = defineEmits<{ moved: [] }>()
const saving = ref(false)
async function move() {
  const rows = targets.value
  if (!rows.length || !rows.every(canRecycle) || saving.value) return
  saving.value = true
  try {
    await api('/experiments/trash', { environment: environment.value, ids: rows.map(row => row.id) })
    await loadList()
    targets.value = []
    emit('moved')
    ElMessage.success(t('已移入本机回收站','Moved to the local recycle bin'))
  } catch (error) { report(error) }
  finally { saving.value = false }
}
</script>
<template>
  <ElDialog :model-value="!!targets.length" append-to-body width="min(480px,94vw)" :close-on-click-modal="false"
    :title="label('moveToBin')+' · '+targets.length" @close="targets=[]">
    <p>{{t('实验将从本机列表、统计和候选来源中隐藏。计算文件和本机索引都会保留，可随时恢复。',
      'Hide these experiments from local lists, totals and candidate sources. Files and the local index are retained. You can restore them at any time.')}}</p>
    <ul class="bin-targets">
      <li v-for="row in targets" :key="row.id"><b>{{row.name}}</b> <code>{{row.id.slice(0,8)}}</code></li>
    </ul>
    <template #footer>
      <div class="row end">
        <button class="button" :disabled="saving" @click="targets=[]">{{t('取消','Cancel')}}</button>
        <button class="button primary" :disabled="saving || !targets.every(canRecycle)" @click="move">{{label('moveToBin')}}</button>
      </div>
    </template>
  </ElDialog>
</template>
