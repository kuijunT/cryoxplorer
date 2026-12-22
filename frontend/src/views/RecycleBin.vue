<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { ElDialog, ElMessage } from 'element-plus'
import { api } from '../api'
import type { Experiment } from '../api/types'
import { hint, label, t, time } from '../locales'
import { binOrigin, capabilities, config, connected, demo, environment, go, host, loadList, report } from '../stores/workspace'
import Badge from '../components/Badge.vue'
import Icon from '../components/Icon.vue'

type Ticket = {
  id: string; name: string; request_id: string; token: string; config_hash: string
  directory: string; expires: number
}
const site = environment.value
const items = shallowRef<Experiment[]>([])
const checks = ref<string[]>([])
const busy = ref(false)
const loading = ref(true)
const selected = shallowRef<Experiment>()
const ticket = shallowRef<Ticket>()
const typed = ref('')
const problem = ref('')
const message = ref('')
let mounted = true
const supported = computed(() => !!capabilities.value?.features?.includes('purge_experiment'))
const sourceTemplates = computed(() => Object.entries(config.value?.templates ?? {})
  .filter(([,settings]) => settings.replay === selected.value?.id).map(([name]) => name))
const restorable = computed(() => items.value.filter(row => !row.purge_request).map(row => row.id))
const canDelete = computed(() => !busy.value && connected.value && ticket.value && selected.value
  && typed.value === ticket.value.name && selected.value.id === ticket.value.id)
function eligible(row: Experiment) {
  return !demo.value && !row.imported && !!row.experiment_dir && supported.value
}
async function reload() {
  const rows = await api<Experiment[]>('/experiments?trashed=true')
  if (!mounted) return
  items.value = rows.filter(row => row.environment === site)
  checks.value = checks.value.filter(id => restorable.value.includes(id))
}
onMounted(async () => {
  try { await reload() } catch (error) { report(error) }
  finally { loading.value = false }
})
onBeforeUnmount(() => { mounted = false })
async function restore(ids: string[]) {
  if (busy.value || !ids.length) return
  busy.value = true
  try {
    await api('/experiments/restore', { environment: site, ids })
    await loadList()
    await reload()
    ElMessage.success(t('已恢复实验','Experiments restored')+' · '+ids.length)
  } catch (error) { report(error) }
  finally { busy.value = false }
}
function close() {
  selected.value = ticket.value = undefined
  typed.value = problem.value = message.value = ''
}
async function inspect(row: Experiment) {
  if (busy.value || !eligible(row) || !connected.value) return
  close()
  selected.value = row
  busy.value = true
  const url = '/experiments/' + row.id + '/purge'
  try {
    if (row.purge_request) {
      const { state } = await api<{ state: string }>(url + '/status', {})
      await reload()
      if (state === 'deleted') {
        close()
        ElMessage.success(t('计算端已确认删除。','Deletion confirmed by the computing agent.'))
        return
      }
      if (state === 'not_started') {
        message.value = t('上次删除尚未执行，可以恢复实验或重新确认。','Deletion had not started. You can restore this experiment or confirm again.')
      } else {
        message.value = t('上次删除未完成。将核验原目录身份并继续清理。','Deletion was interrupted. The original directory will be verified before resuming cleanup.')
      }
    }
    if (mounted) ticket.value = await api<Ticket>(url + '/preview', {})
  } catch (error) { problem.value = error instanceof Error ? error.message : String(error) }
  finally { busy.value = false }
}
async function purge() {
  const preview = ticket.value
  if (!preview || !canDelete.value || environment.value !== site) return
  busy.value = true
  problem.value = ''
  try {
    const result = await api<{ state: string }>(`/experiments/${preview.id}/purge`, {
      name: typed.value, request_id: preview.request_id, token: preview.token,
    })
    if (result.state === 'deleted') {
      close()
      ElMessage.success(t('计算文件已永久删除。','Computation files permanently deleted.'))
    } else message.value = t('请查询删除状态。','Check deletion status.')
  } catch (error) {
    problem.value = error instanceof Error ? error.message : String(error)
    message.value = t('本机登记仍保留。请关闭此窗口并查询删除状态。','The local registration is retained. Close this window and check deletion status.')
  } finally {
    ticket.value = undefined
    typed.value = ''
    busy.value = false
    await reload().catch(report)
  }
}
</script>

<template>
  <div class="row wrap bin-intro">
    <button class="link" @click="go(binOrigin)"><Icon name="back"/>{{label('experimentList')}}</button>
    <span class="grow"/>
    <button class="button" :disabled="busy || !checks.length" @click="restore(checks)">
      <Icon name="refresh" :size="16"/>{{label('restoreExperiment')}} · {{checks.length}}
    </button>
  </div>
  <p class="notice space">{{t('回收站只影响本机显示，不会自动清空。恢复实验会保留索引和浏览位置。',
    'This local recycle bin is never emptied automatically. Restoring an experiment preserves its index and viewing position.')}}</p>
  <p v-if="!demo && !supported && items.length" class="notice warn space">
    {{t('永久删除需要连接支持此功能的新版计算端。','Connect to an updated computing agent for permanent deletion.')}}
  </p>
  <section class="card space">
    <div v-if="items.length" class="table-scroll">
      <table class="run-table">
        <thead><tr>
          <th class="run-check"><input type="checkbox" :aria-label="t('选择所有可恢复实验','Select all restorable experiments')"
            :disabled="!restorable.length" :checked="!!checks.length && checks.length===restorable.length"
            :indeterminate="!!checks.length && checks.length<restorable.length"
            @change="checks=($event.target as HTMLInputElement).checked?[...restorable]:[]"></th>
          <th>{{t('实验名称','Experiment')}}</th><th>{{t('状态','Status')}}</th>
          <th>{{t('移入时间','Moved on')}}</th><th>{{t('操作','Actions')}}</th>
        </tr></thead>
        <tbody><tr v-for="row in items" :key="row.id">
          <td class="run-check"><input v-model="checks" type="checkbox" :value="row.id" :aria-label="row.name" :disabled="!!row.purge_request"></td>
          <td><b>{{row.name}}</b><small>{{row.id.slice(0,8)}} · {{row.imported?t('只读','Read-only'):host?.name}}</small></td>
          <td><Badge :state="row.state?.status"/></td><td>{{time(row.trashed_at)}}</td>
          <td><div class="row">
            <button class="button small" :disabled="busy || !!row.purge_request" @click="restore([row.id])">{{t('恢复','Restore')}}</button>
            <button v-if="eligible(row)" class="link remove-item" :disabled="busy || !connected" @click="inspect(row)">
              {{row.purge_request?t('查询删除状态','Check deletion status'):label('purge')}}
            </button>
          </div></td>
        </tr></tbody>
      </table>
    </div>
    <div class="empty" v-else>{{loading?t('正在读取…','Loading…'):t('回收站为空','The recycle bin is empty')}}</div>
  </section>

  <ElDialog :model-value="!!selected" :title="label('purge')+t('？','?')" width="min(560px,94vw)" append-to-body
    :close-on-click-modal="false" :show-close="!busy" :close-on-press-escape="!busy" @close="close">
    <template v-if="selected">
      <dl class="purge-identity">
        <dt>{{t('实验名称','Experiment')}}</dt><dd><b>{{selected.name}}</b></dd>
        <dt>{{label('environments')}}</dt><dd>{{host?.name}} {{host?.host}}</dd>
        <dt>{{t('实验编号','Experiment ID')}}</dt><dd><code>{{selected.id}}</code></dd>
        <dt>{{t('目录','Directory')}}</dt><dd><code>{{ticket?.directory ?? selected.experiment_dir}}</code></dd>
      </dl>
      <p v-if="message" class="notice warn space">{{message}}</p>
      <div v-if="problem" class="notice error space" role="alert">
        {{hint(problem)}}<small v-if="hint(problem)!==problem">{{problem}}</small>
      </div>
      <p v-else-if="busy" class="muted space">{{t('正在核验计算端状态…','Verifying the computing environment…')}}</p>
      <template v-else-if="ticket">
        <p v-if="sourceTemplates.length" class="notice warn space">
          {{t('以下本机模板会保留，但将失去重放来源。','These local templates will be kept but will lose their replay source.')}}
          {{sourceTemplates.join(' · ')}}
        </p>
        <p class="notice error space">{{t('将删除此实验的运行记录、候选结构、日志和计算结果。此操作无法恢复。',
          'Run records, candidate structures, logs and results will be permanently deleted. This cannot be undone.')}}</p>
        <label class="stack space">{{t('输入完整实验名称确认','Type the exact experiment name to confirm')}}<input v-model="typed" autocomplete="off" maxlength="150"></label>
      </template>
    </template>
    <template #footer>
      <div class="row end">
        <button class="button" :disabled="busy" @click="close">{{t('取消','Cancel')}}</button>
        <button v-if="ticket" class="button danger destructive" :disabled="!canDelete" @click="purge">{{t('永久删除','Delete permanently')}}</button>
      </div>
    </template>
  </ElDialog>
</template>
