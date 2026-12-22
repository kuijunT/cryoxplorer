<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import { ElDialog } from 'element-plus'
import { api, downloadFile } from '../api'
import type { Cell, Experiment, FileItem, FileLocation, FilePage, FilePaths, FileSection } from '../api/types'
import { bytes, hint, t } from '../locales'
import { host } from '../stores/workspace'
import { stamp } from './measurements'
import Icon from './Icon.vue'
import Crystal from './Crystal.vue'

const props = defineProps<{ run: Experiment; paths: FilePaths; initial?: FileLocation }>()
const emit = defineEmits<{ close: []; folder: [FileLocation | null] }>()
const url = '/experiments/' + props.run.id + '/files'
const open = ref(true)
const busy = ref(false)
const error = ref('')
const listing = shallowRef<FilePage>()
const location = shallowRef<FileLocation>()
const cursors = ref<string[]>([''])
const file = shallowRef<FileItem>()
const preview = shallowRef<{ text: string; truncated: boolean }>()
const structure = shallowRef<Cell>()
const sections = computed(() => [
  { section: 'run', title: t('运行记录','Run records'), path: props.paths.run_dir },
  { section: 'outputs', title: t('结构数据','Structures'), path: props.paths.output_dir },
  { section: 'management', title: t('日志与资源记录','Logs and resources'), path: props.paths.management_dir },
] satisfies { section: FileSection; title: string; path?: string }[])
const segments = computed(() => location.value?.path.split('/').filter(Boolean) || [])
const folderTitle = computed(() => sections.value.find(row => row.section === location.value?.section)?.title)
const absolutePath = computed(() => listing.value?.path || props.paths.experiment_dir)

function clearPreview() {
  file.value = preview.value = structure.value = undefined
  error.value = ''
}
async function browse(target?: FileLocation, pages = ['']) {
  if (busy.value) return
  clearPreview()
  if (!target) { listing.value = location.value = undefined; emit('folder', null); return }
  busy.value = true
  try {
    const result = await api<FilePage>(url, { ...target, after: pages.at(-1) })
    listing.value = result
    location.value = target
    emit('folder', target)
    cursors.value = pages
  } catch (e) { error.value = String(e) }
  finally { busy.value = false }
}
function child(item: FileItem): FileLocation {
  return { section: location.value!.section, path: [...segments.value, item.name].join('/') }
}
async function inspect(item: FileItem, action: 'preview'|'structure'|'download') {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const path = child(item)
    if (action === 'download') {
      await downloadFile(props.run.id, path, item.name, item.size || 0)
      return
    }
    clearPreview()
    if (action === 'structure') structure.value = await api<Cell>(url + '/structure', path)
    else preview.value = await api(url + '/preview', path)
    file.value = item
  } catch (e) {
    if (!(e instanceof DOMException && e.name === 'AbortError')) error.value = String(e)
  } finally { busy.value = false }
}
onMounted(() => browse(props.initial))
</script>
<template>
  <ElDialog v-model="open" class="file-dialog" append-to-body width="min(900px,95vw)" top="6vh" :title="t('实验文件','Experiment files')" @closed="emit('close')">
    <div class="row wrap">
      <small class="grow">{{host?.name}} {{host?.host}} · {{t('只读','Read-only')}}</small>
      <button v-if="location" class="icon" :title="t('刷新目录','Refresh folder')" :disabled="busy" @click="browse(location)"><Icon name="refresh" :size="16"/></button>
    </div>
    <div class="file-trail">
      <button class="link" @click="browse()" :disabled="busy"><Icon name="folder"/>{{run.name}}</button>
      <template v-if="location">
        <Icon name="arrow" :size="14"/>
        <button class="link" :disabled="busy" @click="browse({section:location.section,path:''})">{{folderTitle}}</button>
        <template v-for="(part,i) in segments" :key="i">
          <Icon name="arrow" :size="14"/>
          <button class="link" :disabled="busy" @click="browse({section:location.section,path:segments.slice(0,i+1).join('/')})">{{part}}</button>
        </template>
      </template>
    </div>
    <code v-if="absolutePath" class="file-absolute">{{absolutePath}}{{file ? '/'+file.name : ''}}</code>
    <p v-if="busy" role="status" class="muted">{{t('正在读取…','Reading…')}}</p>
    <p class="notice warn" v-if="error" role="alert">{{hint(error)}} <small>{{error}}</small></p>
    <template v-if="file">
      <div class="row wrap">
        <button class="link" :disabled="busy" @click="clearPreview"><Icon name="back" :size="16"/>{{t('返回文件列表','Back to files')}}</button>
        <span class="grow"></span>
        <button class="button small" v-if="preview&&file.structure" :disabled="busy" @click="inspect(file,'structure')">3D</button>
        <button class="button small" v-if="structure" :disabled="busy" @click="inspect(file,'preview')">{{t('原文','Text')}}</button>
        <button class="button small" :disabled="busy" @click="inspect(file,'download')"><Icon name="download" :size="15"/>{{t('下载','Download')}} · {{bytes(file.size)}}</button>
      </div>
      <template v-if="preview">
        <pre class="code" data-test="file-preview">{{preview.text}}</pre>
        <small v-if="preview.truncated">{{t('只预览前 128 KiB，下载可查看完整内容。','Showing the first 128 KiB. Download for the full file.')}}</small>
      </template>
      <template v-if="structure">
        <div class="card space"><Crystal :cell="structure"/></div>
        <small>{{t('原始文件预览，收敛状态和排名请查看结果分析。','Raw structure preview. See Analysis for verified convergence and rankings.')}}</small>
      </template>
    </template>
    <template v-else-if="listing">
      <div class="table-scroll">
        <table class="file-table">
          <thead><tr><th>{{t('文件名','Name')}}</th><th>{{t('大小','Size')}}</th><th>{{t('修改时间','Modified')}}</th><th>{{t('操作','Actions')}}</th></tr></thead>
          <tbody>
            <tr v-for="item in listing.items" :key="item.name">
              <td>
                <button v-if="item.directory" class="link" :disabled="busy" @click="browse(child(item))"><Icon name="folder" :size="16"/>{{item.name}}</button>
                <span v-else>{{item.name}}</span>
              </td>
              <td>{{bytes(item.size)}}</td><td>{{stamp(item.modified)}}</td>
              <td>
                <button v-if="item.directory" class="link" :disabled="busy" @click="browse(child(item))">{{t('打开','Open')}}</button>
                <div v-else class="row">
                  <button class="link" v-if="item.preview" :disabled="busy" @click="inspect(item,'preview')">{{t('预览','Preview')}}</button>
                  <button class="link" v-if="item.structure" :disabled="busy" @click="inspect(item,'structure')">3D</button>
                  <button class="link" :disabled="busy" @click="inspect(item,'download')"><Icon name="download" :size="15"/>{{t('下载','Download')}}</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
        <p v-if="!listing.items.length" class="empty">{{t('此处暂无可见的计算文件。','No visible calculation files in this folder.')}}</p>
      </div>
      <div class="row space" v-if="cursors.length>1 || listing.next">
        <button class="button small" :disabled="busy||cursors.length===1" @click="browse(location,cursors.slice(0,-1))">{{t('上一页','Previous')}}</button>
        <span>{{cursors.length}}</span>
        <button class="button small" :disabled="busy||!listing.next" @click="listing.next&&browse(location,[...cursors,listing.next])">{{t('下一页','Next')}}</button>
      </div>
    </template>
    <template v-else>
      <button v-for="row in sections" :key="row.section" class="storage-location" :disabled="busy" @click="browse({section:row.section,path:''})">
        <Icon name="folder"/><span>{{row.title}}<code>{{row.path}}</code></span><Icon name="arrow" :size="16"/>
      </button>
    </template>
  </ElDialog>
</template>
