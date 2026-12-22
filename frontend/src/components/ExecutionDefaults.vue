<script setup lang="ts">
import { computed, ref } from 'vue'
import { api } from '../api'
import type { Environment, Capabilities } from '../api/types'
import { t } from '../locales'
import { useSlurm } from '../stores/slurm'
import SlurmSelector from './SlurmSelector.vue'
import Icon from './Icon.vue'

const props = defineProps<{ profile: Environment; capabilities: Capabilities; wizard?: boolean }>()
const emit = defineEmits<{ saved: [profile: Environment] }>()
const detected = computed(() => !!props.capabilities.tools.sbatch && !!props.capabilities.tools.squeue)
const mode = ref(props.capabilities.slurm_only ? 'slurm' : props.profile.defaults?.execution ?? (detected.value ? 'slurm' : 'direct'))
const gpu = ref(false)
const selection = useSlurm(props.profile, () => props.capabilities, () => mode.value === 'slurm', () => gpu.value)
const problem = ref('')
const busy = ref(false)
async function save() {
  if (busy.value || selection.issue || selection.otherIssue) return
  busy.value = true
  problem.value = ''
  try {
    const settings = {
      execution: mode.value, slurm: selection.forSave('cpu'), gpu_slurm: selection.forSave('gpu'),
      ...(mode.value === 'slurm' ? { saved_mode: selection.mode } : {}),
    }
    const saved = await api<Environment>('/environments/' + props.profile.id + '/defaults', settings)
    emit('saved', saved)
  } catch (error) { problem.value = String(error) }
  finally { busy.value = false }
}
</script>
<template>
  <form class="stack" data-test="execution-defaults" @submit.prevent="save">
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
      <div class="row wrap">
        <button type="button" class="button small" :class="{primary:!gpu}" :aria-pressed="!gpu" @click="gpu=false">{{t('CPU 任务','CPU tasks')}}</button>
        <button type="button" class="button small" :class="{primary:gpu}" :aria-pressed="gpu" @click="gpu=true">{{t('GPU 任务','GPU tasks')}}</button>
      </div>
      <SlurmSelector :form="selection" limits/>
      <p v-if="selection.otherIssue" class="notice warn" role="alert">{{selection.otherIssue}}</p>
      <p class="muted">{{t('本机分别记住 CPU 和 GPU 任务的资源选择。保存后供下次检查和新实验使用，不会提交作业。','CPU and GPU choices are remembered separately on this computer. Saving applies to new experiments and checks without submitting a job.')}}</p>
    </template>
    <p v-if="problem" class="notice error" role="alert">{{problem}}</p>
    <button type="submit" class="button primary" :disabled="busy || !!selection.issue || !!selection.otherIssue"><Icon name="check"/>{{wizard?t('保存并进入工作区','Save and open workspace'):t('保存默认配置','Save defaults')}}</button>
  </form>
</template>
