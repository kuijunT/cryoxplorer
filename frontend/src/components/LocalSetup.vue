<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElDialog } from 'element-plus'
import { api } from '../api'
import type { Bootstrap, Capabilities } from '../api/types'
import { capabilities, config, connect, connected, environment } from '../stores/workspace'
import { t } from '../locales'
import InstallAssistant from './InstallAssistant.vue'

const props = defineProps<{ directory?: string }>()
const emit = defineEmits<{ close: [] }>()
const directory = ref(props.directory || config.value?.environments.find(h => h.id === 'local')?.directory || '')
const found = ref<string[]>([])
const interpreters = ref<string[]>([])
const show = ref(false)
const problem = ref('')
const busy = ref(false)
async function scan() {
  problem.value = ''
  busy.value = true
  try {
    const data = await api<{ environments: string[]; interpreters: string[] }>('/environments/local/discover', {})
    found.value = data.environments
    interpreters.value = data.interpreters
    if (!directory.value) directory.value = found.value[0] || ''
  } catch (e) { problem.value = String(e) }
  finally { busy.value = false }
}
async function useDirectory() {
  busy.value = true
  try {
    const caps = await api<Capabilities>('/environments/local/check', { directory: directory.value })
    config.value = await api<Bootstrap>('/environments')
    await connect('local', false, caps)
    emit('close')
  } catch (e) {
    if (environment.value === 'local') { connected.value = false; capabilities.value = undefined }
    problem.value = String(e)
  } finally { busy.value = false }
}
onMounted(scan)
</script>
<template>
  <ElDialog v-if="!show" :model-value="true" :title="t('选择本机计算端','Select local Core')" @close="emit('close')" width="min(540px,94vw)" append-to-body>
    <div class="stack">
      <p class="muted">{{t('选择本人信任的 Linux 环境，目录内须有 bin/matcsg。','Choose a trusted Linux installation containing bin/matcsg.')}}</p>
      <select v-if="found.length" v-model="directory"><option v-for="p in found" :key="p" :value="p">{{p||'PATH'}}</option><option v-if="!found.includes(directory)" :value="directory">{{directory}}</option></select>
      <label>{{t('主环境目录','Core directory')}}<input v-model.trim="directory" placeholder="~/matcsg-envs/workbench"></label>
      <p v-if="problem" class="notice error">{{problem}}</p>
      <div class="row wrap">
        <button class="button primary" :disabled="busy" @click="useDirectory">{{t('使用此环境','Use environment')}}</button>
        <button class="button" @click="show=true">{{t('安装助手','Installation assistant')}}</button>
        <button class="link" :disabled="busy" @click="scan">{{t('重新发现','Rescan')}}</button>
      </div>
    </div>
  </ElDialog>
  <InstallAssistant v-else machine="Linux" :directory="directory" :paths="interpreters" @recheck="value=>{show=false;directory=value;scan()}" @close="show=false"/>
</template>
