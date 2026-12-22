<script setup lang="ts">
import { computed } from 'vue'
import type { ModelCheck } from '../api/types'
import { t } from '../locales'
import { modelTitle } from './modelProfiles'
import OfficialResources from './OfficialResources.vue'

const props = defineProps<{ models: ModelCheck[]; name?: string; busy?: boolean; kind?: string; readOnly?: boolean }>()
defineEmits<{ refresh: []; repair: [models: string[]] }>()
const ready = computed(() => props.models.filter(row => row.status === 'ready').length)
const incomplete = computed(() => props.models.filter(row => row.status !== 'ready').map(row => row.model_id))

function explanation(row: ModelCheck) {
  if (row.status === 'missing') return row.reason && row.reason !== row.model_id
    ? t('缺少 ', 'Missing ') + row.reason : t('尚未下载此模型。', 'Model not downloaded.')
  if (row.reason?.includes('Git LFS')) return t('已下载源码，权重仍是 Git LFS 占位文件。', 'Source downloaded. The weights are still a Git LFS pointer.')
  if (row.reason?.includes('SHA-256')) return t('模型文件损坏或版本不匹配，请核对 ', 'File damaged or incompatible. Check ') +
    (row.reason.startsWith('Checkpoint') ? '*.ckpt' : row.reason.split(' ')[0])
  if (row.reason?.includes('exactly one')) return t('请在模型文件夹中只保留一个 .ckpt 文件。', 'Use exactly one .ckpt file in this model folder.')
  if (row.reason?.startsWith('Empty or unreadable model file: ')) return t('文件为空或无法读取，请检查 ', 'Empty or unreadable file. Check ') + row.reason.split(': ').at(-1)
  return row.reason
}
function action(row: ModelCheck) {
  if (row.reason?.includes('Git LFS')) return t('补齐权重', 'Fetch weights')
  if (row.status === 'invalid') return t('查看修复方法', 'Repair options')
  if (row.reason && row.reason !== row.model_id) return t('查看目录要求', 'Required files')
  return t('获取模型', 'Get model')
}
</script>

<template>
  <section class="model-checklist" data-test="model-checklist" :aria-busy="busy">
    <div class="row wrap">
      <strong v-if="name">{{name}}</strong>
      <b role="status">{{t('已识别模型','Verified models')}} · {{ready}} / {{models.length}}</b>
      <span class="grow"/>
      <button v-if="!readOnly" type="button" class="link" :disabled="busy" @click="$emit('refresh')">
        {{busy?t('正在核对文件…','Verifying files…'):t('重新识别','Rescan models')}}
      </button>
    </div>
    <p v-if="!ready" class="notice warn">{{t('没有可用模型。请检查根目录是否填到了单个模型里面，或用安装助手补齐文件。','No verified models. Check that you entered the parent folder or use the installation assistant to add files.')}}</p>
    <small v-else-if="ready<models.length">{{t('已通过的模型可以使用。补齐其他文件后重新识别即可。','Verified models are usable. Rescan after adding the remaining files.')}}</small>
    <ul>
      <li v-for="row in models" :key="row.model_id" :data-state="row.status">
        <span :title="row.model_dir">{{t(...modelTitle(row.model_id))}}<small>{{row.model_id}}</small></span>
        <b class="setup-state" :class="row.status">{{row.status==='ready'?t('可用','Ready'):row.status==='missing'?t('缺失','Missing'):t('校验失败','Invalid')}}</b>
        <div v-if="row.status!=='ready'" class="row wrap reason">
          <small>{{explanation(row)}}</small>
          <button v-if="kind && !readOnly" type="button" :disabled="busy" class="link" @click="$emit('repair',[row.model_id])">{{action(row)}}</button>
        </div>
      </li>
    </ul>
    <div v-if="kind && incomplete.length && !readOnly" class="footer row wrap">
      <button type="button" class="button small" data-test="repair-missing" :disabled="busy" @click="$emit('repair',incomplete)">{{t('补齐缺失模型','Add missing models')}}</button>
      <OfficialResources :kind="kind"/>
    </div>
  </section>
</template>

<style scoped>
.model-checklist { border: 1px solid var(--edge); border-radius: 10px; padding: 14px 16px; min-width: 0 }
.model-checklist > small { display:block; margin-top: 6px }
ul { list-style: none; padding: 0; margin: 10px 0 0 }
li { display: grid; grid-template-columns: minmax(0,1fr) auto; align-items: center; gap: 3px 12px; border-top: 1px solid var(--rule); padding: 7px 0; overflow-wrap: anywhere }
li small { display: block; font-size: 12px }
.reason { grid-column: 1 / -1 }
.reason small { flex: 1 1 160px }
.reason button { font-size: 13px }
.footer { padding-top: 12px; border-top: 1px solid var(--rule) }
.invalid, li[data-state=invalid] .reason { color: var(--red) }
</style>
