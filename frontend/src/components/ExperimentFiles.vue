<script setup lang="ts">
import { computed, defineAsyncComponent, ref, shallowRef, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import type { Experiment, FileLocation, FilePaths, UsageReport } from '../api/types'
import { hint, t } from '../locales'
import { capabilities, connected, demo, host } from '../stores/workspace'
import { position } from '../stores/position'
import Icon from './Icon.vue'

const FileBrowser = defineAsyncComponent(() => import('./FileBrowser.vue'))
const props = defineProps<{ run: Experiment }>()
const emit = defineEmits<{ logs: [] }>()
const url = '/experiments/' + props.run.id
const paths = shallowRef<FilePaths>(props.run)
const nodes = ref<string[]>([])
const available = computed(() => connected.value && !!capabilities.value?.features?.includes('experiment_files'))
const problem = ref('')
const initial = ref<FileLocation>()
const open = ref(false)
const generationTask = ref('')
const trajectoryTasks = computed(() => props.run.settings?.generation?.parameters.record_trajectories
  ? props.run.settings.generation.tasks?.map(task => task.task_id) ?? [] : [])
watch(trajectoryTasks, tasks => {
  if (!tasks.includes(generationTask.value)) generationTask.value = tasks[0] ?? ''
}, { immediate: true })
const locations = computed(() => [
  { title: t('实验目录','Experiment folder'), value: paths.value.experiment_dir },
  { title: t('运行记录','Run records'), value: paths.value.run_dir, section: 'run' },
  { title: t('结构数据','Structures'), value: paths.value.output_dir, section: 'outputs' },
  { title: t('资源记录','Resource history'), value: paths.value.resource_dir, section: 'management', path: 'resources' },
] as const)

function displayPath(path: string) {
  const base = paths.value.experiment_dir
  return base && path.startsWith(base+'/') ? path.slice(base.length+1) : path
}

watch([available, () => props.run.state?.status], async ([ready], _, onCleanup) => {
  if (!ready) { open.value = false; return }
  let current = true
  onCleanup(() => { current = false })
  try {
    const result = await api<FilePaths>(url + '/files')
    if (current) { paths.value = result; problem.value = '' }
  } catch (e) { if (current) problem.value = String(e) }
}, { immediate: true })

watch([available, () => props.run.state?.status], async ([ready], _, onCleanup) => {
  if (!ready || props.run.imported || !capabilities.value?.features?.includes('usage')) return
  let current = true
  onCleanup(() => { current = false })
  try {
    const summary = await api<UsageReport>(url + '/resources/summary')
    if (current) nodes.value = summary.total.nodes
  } catch { if (current) nodes.value = [] }
}, { immediate: true })

function browse(location?: FileLocation) {
  initial.value = location ?? position.file ?? undefined
  open.value = true
}
async function copy(path: string) {
  try {
    await navigator.clipboard.writeText(path)
    ElMessage.success(t('已复制路径','Path copied'))
  } catch {
    ElMessage.warning(t('请选中路径手动复制。','Select the path and copy it manually.'))
  }
}
</script>
<template>
  <div class="experiment-files">
    <div class="row wrap">
      <h3>{{t('数据与文件','Data and files')}}</h3>
      <span v-if="demo" class="muted">{{t('演示数据仅供体验，没有真实的计算目录。','Simulated data has no physical computation folder.')}}</span>
      <template v-else>
        <small class="grow">
          {{host?.kind==='ssh'?t('远程','Remote'):t('本机','Local')}} · {{host?.name}} {{host?.host}}
          <span v-if="nodes.length"> · {{t('计算节点','Compute nodes')}} {{nodes.join(', ')}}</span>
        </small>
        <button class="button small" v-if="available" @click="browse()" data-test="browse-files"><Icon name="folder" :size="16"/>{{t('浏览实验文件','Browse files')}}</button>
      </template>
    </div>
    <template v-if="!demo">
      <div class="row wrap" v-if="available && generationTask">
        <label class="inline">{{t('生成轨迹','Generation trajectories')}}
          <select v-model="generationTask" data-test="trajectory-task">
            <option v-for="key in trajectoryTasks" :key="key" :value="key">{{key}}</option>
          </select>
        </label>
        <button class="button small" data-test="trajectory-files"
          @click="browse({section:'run', path:generationTask+'/generation-trajectories'})">{{t('查看并下载 EXTXYZ','Browse and download EXTXYZ')}}</button>
      </div>
      <div class="file-locations">
        <template v-for="item in locations" :key="item.title">
          <div class="file-location" v-if="item.value">
            <span>{{item.title}}</span>
            <code :title="item.value">{{displayPath(item.value)}}</code>
            <button class="icon" :title="t('复制完整路径','Copy full path')+' · '+item.title" @click="copy(item.value)"><Icon name="copy" :size="16"/></button>
            <button v-if="available && 'section' in item" class="link" @click="browse({section:item.section,path:'path' in item?item.path:''})">{{t('查看','View')}}</button>
          </div>
        </template>
        <div class="file-location">
          <span>{{t('计算日志','Calculation logs')}}</span>
          <code>worker.log · generation.log {{run.backend ? '· ap.log' : ''}} {{run.settings?.slurm ? '· Slurm' : ''}}</code>
          <button class="link" :disabled="!connected" @click="emit('logs')">{{t('查看','View')}}</button>
        </div>
      </div>
      <p v-if="!connected" class="muted">{{t('当前显示上次登记的路径，重新连接后可浏览文件。','Showing cached paths. Reconnect to browse files.')}}</p>
      <p v-else-if="!available" class="muted">{{t('升级 Linux 计算端并重新连接，即可在此浏览文件。','Upgrade the Linux computing agent and reconnect to browse files here.')}}</p>
      <p v-if="problem" class="notice warn">{{hint(problem)}} <small>{{problem}}</small></p>
      <FileBrowser v-if="open" :run="run" :paths="paths" :initial="initial" @close="open=false" @folder="position.file=$event"/>
    </template>
  </div>
</template>
