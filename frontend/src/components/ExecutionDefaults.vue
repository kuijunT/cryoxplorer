<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { api } from '../api'
import type { Environment, Capabilities } from '../api/types'
import { label, t } from '../locales'
import Icon from './Icon.vue'

const props = defineProps<{ profile: Environment; capabilities: Capabilities; wizard?: boolean }>()
const emit = defineEmits<{ saved: [profile: Environment] }>()
const detected = computed(() => !!props.capabilities.tools.sbatch && !!props.capabilities.tools.squeue)
const mode = ref(props.capabilities.slurm_only ? 'slurm' : props.profile.defaults?.execution ?? (detected.value ? 'slurm' : 'direct'))
const fields = reactive<Record<string, string | number>>({
  partition: '', account: '', cpus_per_task: '', memory: '', gres: '', time_limit: '', ...props.profile.defaults?.slurm,
})
const hints: Record<string, string> = { partition: 'gpu', account: 'project', memory: '8G', gres: 'gpu:1', time_limit: '02:00:00' }
const problem = ref('')
const busy = ref(false)
async function save() {
  busy.value = true
  problem.value = ''
  try {
    const slurm = Object.fromEntries(Object.entries(fields).filter(([, v]) => v !== ''))
    const saved = await api<Environment>(`/environments/${props.profile.id}/defaults`, { execution: mode.value, slurm })
    emit('saved', saved)
  } catch (error) { problem.value = String(error) }
  finally { busy.value = false }
}
</script>
<template>
  <form class="stack" @submit.prevent="save">
    <label>{{t('默认执行方式','Default execution')}}
      <select v-model="mode">
        <option value="slurm">Slurm {{detected?t('（推荐）','(recommended)'):''}}</option>
        <option value="direct" :disabled="capabilities.slurm_only">{{t('直接计算','Direct execution')}}</option>
      </select>
    </label>
    <p v-if="capabilities.slurm_only" class="muted">{{ t('此环境仅允许 Slurm 调度。','This environment requires Slurm.') }}</p>
    <p v-else-if="mode==='direct'" class="muted">{{t('请确认该节点允许直接运行计算任务。','Check that direct computation is allowed on this node.')}}</p>
    <template v-if="mode==='slurm'">
      <p v-if="!detected" class="notice warn">{{t('未检测到完整的 Slurm 工具。提交前请检查 sbatch 和 squeue。','Check sbatch and squeue availability before submission.')}}</p>
      <div class="fields">
        <label v-for="(_, key) in fields" :key="key">{{label(String(key))}}
          <input v-if="key==='cpus_per_task'" v-model.number="fields[key]" type="number" min="1" max="65536" placeholder="4">
          <input v-else v-model.trim="fields[key]" :placeholder="hints[key]" maxlength="128">
        </label>
      </div>
      <p class="muted">{{t('留空时使用计算端默认设置。提交前仍须预检。','Leave fields blank for compute defaults. Preflight still runs before submission.')}}</p>
    </template>
    <p v-if="problem" class="notice error" role="alert">{{problem}}</p>
    <button type="submit" class="button primary" :disabled="busy"><Icon name="check"/>{{wizard?t('保存并进入工作区','Save and open workspace'):t('保存默认配置','Save defaults')}}</button>
  </form>
</template>
