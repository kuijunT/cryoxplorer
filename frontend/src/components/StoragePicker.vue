<script setup lang="ts">
import { onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { ElDialog } from 'element-plus'
import { api } from '../api'
import type { DirectoryPage, StorageInfo } from '../api/types'
import { bytes, hint, t } from '../locales'
import { capabilities, environment, host } from '../stores/workspace'
import Icon from './Icon.vue'
import StorageLocations from './StorageLocations.vue'

const path = defineModel<string>({ required: true })
const props = defineProps<{ name: string; id: string }>()
const url = `/environments/${environment.value}/storage`
const info = shallowRef<StorageInfo>()
const message = ref('')
const dialog = ref(false)
const listing = shallowRef<DirectoryPage>()
const folder = ref('')
const busy = ref(false)
const error = ref('')
const adding = ref(false)
let sequence = 0
let timer: ReturnType<typeof setTimeout> | undefined
async function check() {
  clearTimeout(timer)
  const current = ++sequence
  try {
    const result = await api<StorageInfo>(url + '/check', { path: path.value, name: props.name.trim(), id: props.id })
    if (sequence !== current) throw Error(t('保存位置已变化，请重新检查。', 'Location changed. Please check again.'))
    message.value = ''
    info.value = result
    return result
  } catch (e) {
    if (sequence === current) message.value = String(e)
    throw e
  }
}
watch([path, () => props.name], () => {
  sequence++
  clearTimeout(timer)
  info.value = undefined
  message.value = ''
  timer = setTimeout(() => check().catch(() => undefined), 300)
}, { immediate: true })
onBeforeUnmount(() => { clearTimeout(timer); sequence++ })
defineExpose({ check })

async function browse(target: string, after?: string, create = false) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    if (create) {
      const added = await api<StorageInfo>(url + '/mkdir', { path: target, name: folder.value })
      target = added.path
    }
    const result = await api<DirectoryPage>(url + '/browse', { path: target, after })
    listing.value = after && listing.value ? { ...result, items: [...listing.value.items, ...result.items] } : result
    folder.value = ''
    adding.value = false
  } catch (e) { error.value = String(e) }
  finally { busy.value = false }
}
function open() {
  listing.value = undefined
  error.value = folder.value = ''
  adding.value = false
  dialog.value = true
  if (path.value && info.value) void browse(info.value.path)
}
function select(target: string) {
  path.value = target === capabilities.value?.workspace ? '' : target
  dialog.value = false
}
function up() {
  const page = listing.value
  if (!page) return
  if (page.path !== page.root) return browse(page.path.slice(0, page.path.lastIndexOf('/')))
  adding.value = false
  error.value = folder.value = ''
  listing.value = undefined
}
</script>

<template>
  <div class="storage-field">
    <label for="storage-parent">{{t('保存位置（选填）','Save location (optional)')}}</label>
    <div class="row">
      <input id="storage-parent" name="storage" data-test="storage-path" maxlength="4096" v-model="path" :placeholder="capabilities?.workspace" spellcheck="false">
      <button type="button" class="button" @click="open"><Icon name="folder" :size="16"/>{{t('浏览','Browse')}}</button>
    </div>
    <small>{{host?.kind==='ssh'?t('远程服务器','Remote host')+' · '+host.host:t('本机 Linux','Local Linux')}} ·
      {{t('留空使用默认工作区','Leave empty for the default workspace')}}
      <button type="button" class="link" v-if="path" @click="path=''">{{t('恢复默认','Reset')}}</button>
    </small>
    <div v-if="info" class="location-preview">
      <div class="row wrap"><span class="grow">{{info.experiment_dir?t('实际保存目录','Experiment folder'):t('父目录','Parent folder')}}</span>
        <small><Icon name="check" :size="14"/> {{t('可读写','Read & write')}} · {{bytes(info.free_bytes)}} {{t('可用','free')}}</small>
      </div>
      <code data-test="actual-directory">{{info.experiment_dir || info.path}}</code>
    </div>
    <p v-if="message" role="alert" class="notice warn">{{hint(message)}} <small>{{message}}</small></p>
  </div>
  <ElDialog v-model="dialog" :title="t('选择保存位置','Choose save location')" width="min(620px,94vw)" append-to-body destroy-on-close>
    <div class="storage-browser">
      <small>{{host?.name}} {{host?.host}}</small>
      <StorageLocations v-if="!listing" selectable @choose="browse($event)"/>
      <template v-else>
        <div class="row">
          <button type="button" class="icon" :title="t('上一级','Up one level')" :disabled="busy" @click="up"><Icon name="back"/></button>
          <code class="grow">{{listing.path}}</code>
          <button type="button" class="link" :disabled="busy" @click="adding=true"><Icon name="plus" :size="15"/>{{t('新建文件夹','New folder')}}</button>
        </div>
        <div v-if="adding" class="row">
          <input class="grow" v-model="folder" maxlength="255" :aria-label="t('文件夹名称','Folder name')" @keydown.enter.prevent="browse(listing.path,undefined,true)">
          <button type="button" class="button small" :disabled="!folder.trim()||busy" @click="browse(listing.path,undefined,true)">{{t('创建并进入','Create and open')}}</button>
          <button type="button" class="icon" :title="t('取消','Cancel')" @click="adding=false;folder=''"><Icon name="close"/></button>
        </div>
        <div class="folder-list">
          <button type="button" v-for="child in listing.items" :key="child" :disabled="busy" @click="browse(listing.path+'/'+child)">
            <Icon name="folder"/><span class="grow">{{child}}</span><Icon name="arrow" :size="14"/>
          </button>
          <p class="muted" v-if="!listing.items.length">{{t('没有可浏览的子目录','No project subfolders')}}</p>
          <button type="button" v-if="listing.next" class="link" :disabled="busy" @click="browse(listing.path,listing.next)">{{t('加载更多','Load more')}}</button>
        </div>
        <div class="row">
          <small class="grow">{{bytes(listing.free_bytes)}} {{t('可用','free')}}</small>
          <button type="button" class="button primary" :disabled="busy" @click="select(listing.path)">{{t('选择此目录','Use this folder')}}</button>
        </div>
      </template>
      <p class="notice warn" role="alert" v-if="error">{{hint(error)}} <small>{{error}}</small></p>
    </div>
  </ElDialog>
</template>
