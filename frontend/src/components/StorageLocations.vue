<script setup lang="ts">
import { onMounted, ref, shallowRef } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import type { StorageInfo } from '../api/types'
import { bytes, hint, t } from '../locales'
import { environment, host } from '../stores/workspace'
import Icon from './Icon.vue'

defineProps<{ selectable?: boolean }>()
const emit = defineEmits<{ choose: [path: string] }>()
const url = `/environments/${environment.value}/storage`
const roots = shallowRef<StorageInfo[]>([])
const adding = ref(false)
const busy = ref(false)
const path = ref('')
const error = ref('')
async function load(authorize = false) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    if (!authorize) {
      roots.value = await api<StorageInfo[]>(url)
      return
    }
    const info = await api<StorageInfo>(url + '/check', { path: path.value, new_root: true })
    const prompt = t('允许在此目录中浏览子目录、新建文件夹和保存实验？', 'Allow browsing subfolders, creating folders and saving experiments here?')
    if (!confirm([prompt, host.value?.host || host.value?.name, info.path, bytes(info.free_bytes) + ' ' + t('可用','free')].join('\n'))) return
    roots.value = await api<StorageInfo[]>(url + '/authorize', { path: info.path, confirmed: true })
    path.value = ''
    adding.value = false
    ElMessage.success(t('已添加存储位置', 'Storage location added'))
    emit('choose', info.path)
  } catch (e) { error.value = String(e) }
  finally { busy.value = false }
}
onMounted(() => load())
</script>
<template>
  <div class="storage-locations">
    <div class="row wrap">
      <h3 class="grow">{{ t('存储位置','Storage locations') }}</h3>
      <button type="button" class="link" v-if="!adding" @click="adding=true;error=''">
        <Icon name="plus" :size="15"/>{{ t('添加存储位置','Add storage location') }}
      </button>
    </div>
    <div v-if="adding" class="location-add">
      <label>{{ t('计算端已有的个人专用目录','Existing personal directory on the computing host') }}
        <input v-model="path" :disabled="busy" :placeholder="t('例如 ~/projects','e.g. ~/projects')" maxlength="4096" data-test="storage-root" @keydown.enter.prevent="load(true)">
      </label>
      <small>{{t('目录须归你所有，且其他用户不可写。请填写绝对路径或以 ~/ 开头的路径。','Use an absolute or ~/ path you own. Others must not have write access.')}}</small>
      <div class="row">
        <button type="button" class="button small primary" :disabled="busy||!path.trim()" @click="load(true)">{{ t('检查并授权','Check and authorize') }}</button>
        <button type="button" class="button small" :disabled="busy" @click="adding=false;error='';path=''">{{t('取消','Cancel')}}</button>
      </div>
    </div>
    <p class="notice warn" v-if="error" role="alert">{{hint(error)}} <small>{{error}}</small></p>
    <div v-if="busy&&!roots.length" class="muted">{{t('正在检查存储位置…','Checking storage…')}}</div>
    <div v-for="(item,i) in roots" :key="item.path" class="storage-location">
      <Icon name="folder"/>
      <div>
        <code>{{item.path}}</code>
        <small>{{i===0?t('默认工作区','Default workspace'):t('已授权','Authorized')}} ·
          {{item.writable ? bytes(item.free_bytes)+' '+t('可用','free') : t('不可用，请检查挂载和权限','Unavailable. Check mount and permissions.')}}
        </small>
      </div>
      <button type="button" v-if="selectable" :disabled="!item.writable||busy" class="button small" @click="emit('choose',item.path)">
        {{t('打开','Open')}}<Icon name="arrow" :size="14"/>
      </button>
    </div>
  </div>
</template>
