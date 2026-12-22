<script setup lang="ts">
import TargetSummary from '../components/TargetSummary.vue'
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { api, newId } from '../api'
import type { Experiment } from '../api/types'
import { fixed, label, num, t, time } from '../locales'
import { moduleOf, modules } from '../modules'
import { active, connected, create, current, demo, go, loadList, refresh, report, returnPanel, totals, working } from '../stores/workspace'
import { activeTask, openPosition, position, positionFailed, positionNotice, positionReady, waitingForCandidate } from '../stores/position'
import AutomaticSummary from '../components/AutomaticSummary.vue'
import Badge from '../components/Badge.vue'
import ExperimentFiles from '../components/ExperimentFiles.vue'
import ExperimentMenu from '../components/ExperimentMenu.vue'
import Icon from '../components/Icon.vue'
import RecycleDialog from '../components/RecycleDialog.vue'
import RunSelect from '../components/RunSelect.vue'
import TabBar from '../components/TabBar.vue'

const Analysis = defineAsyncComponent(() => import('./Analysis.vue'))
const Viewer = defineAsyncComponent(() => import('./Viewer.vue'))
const ResourceMonitor = defineAsyncComponent(() => import('../components/ResourceMonitor.vue'))
const Logs = defineAsyncComponent(() => import('./Logs.vue'))
const busy = ref(false)
const reindexing = ref('')
const targets = ref<Experiment[]>([])
const tabs = computed(() => (moduleOf(current.value)?.tabs ?? []).map(key =>
  ({ key, title: label(key === 'overview' ? 'experimentOverview' : key) })))
const tasks = computed(() => current.value?.state?.tasks.filter(row =>
  (row.formula || row.task_id || '').toLowerCase().includes(position.task_search.toLowerCase())) || [])
watch(() => current.value?.incomplete, incomplete => {
  const run = current.value
  if (run && !incomplete && !reindexing.value && waitingForCandidate.value && positionReady.value === run.id) {
    void openPosition(run).catch(report)
  }
})
function showTask(name: string) {
  activeTask.value = name
  position.tab = 'analysis'
}
// Only a hint. Normal status sync must validate and index the result before it is shown.
const awaitingFirst = computed(() => {
  const run = current.value
  return connected.value && !demo.value && run?.resources?.automatic && !run.imported &&
    run.state?.status === 'RUNNING' && !run.state.first_available ? run.id : ''
})
watch(awaitingFirst, (uid, _, onCleanup) => {
  if (!uid) return
  let stopped = false
  const end = performance.now() + 60000
  let timer: number
  async function check() {
    if (stopped || performance.now() > end) return
    if (!document.hidden) {
      try {
        const hint = await api<{ ready: boolean }>(`/experiments/${uid}/first-ready`)
        if (stopped || uid !== awaitingFirst.value) return
        if (hint.ready) {
          await refresh(false, uid)
          return
        }
      } catch {
        // Older agents and disconnected sessions keep the usual five-second refresh.
        return
      }
    }
    timer = window.setTimeout(check, 1000)
  }
  timer = window.setTimeout(check, 1000)
  onCleanup(() => { stopped = true; window.clearTimeout(timer) })
}, { immediate: true })
async function act(action: 'stop' | 'resume' | 'forget' | 'reset') {
  const messages = {
    stop: t('停止整个实验？已完成的候选会保留。', 'Stop this entire experiment? Committed candidates will be kept.'),
    resume: t('使用原始配置续跑？', 'Resume using the original settings?'),
    forget: t('移除本机登记及索引？计算文件会保留。', 'Forget local registration and index? Run files will remain.'),
    reset: t('清除并重新同步本机候选索引？', 'Clear and rebuild the local candidate index?'),
  }
  const e = current.value
  if (!e || !confirm(e.name + '\n' + messages[action])) return
  busy.value = true
  if (action === 'reset') reindexing.value = e.id
  const url = '/experiments/' + e.id
  try {
    if (action === 'forget' || action === 'reset') {
      await api(url + '?forget=' + (action === 'forget'), undefined, 'DELETE')
      if (action === 'reset') {
        await loadList()
        await refresh(true, e.id)
        if (current.value?.id === e.id && positionReady.value === e.id) await openPosition(current.value)
      }
    } else {
      await api(url + '/' + action, { confirmed: true, request_id: newId() })
    }
    await loadList()
  } catch (error) {
    report(error)
    if (action === 'stop' || action === 'resume') await loadList().catch(report)
  }
  finally { reindexing.value = ''; busy.value = false }
}
</script>
<template>
  <template v-if="current">
    <nav class="detail-crumb row wrap" :aria-label="t('返回实验列表','Back to list')">
      <button class="link" @click="go(returnPanel)"><Icon name="back" :size="16"/>{{label(returnPanel)}}</button>
      <template v-if="modules.length>1 && returnPanel==='experiments'">
        <span>/</span><button class="link" @click="go('structure')">{{label('structure')}}</button>
      </template>
    </nav>
    <header class="detail-head row wrap">
      <RunSelect/>
      <div class="actions wrap">
        <button class="icon" :title="t('刷新','Refresh')" :aria-label="t('刷新','Refresh')" :disabled="working||!connected" @click="refresh(true,current.id)">
          <Icon name="refresh" :class="{spin:working}"/>
        </button>
        <button v-if="current.settings" class="button" :disabled="!connected" @click="create(current.settings)">
          <Icon name="copy" :size="15"/>{{t('复制实验','Copy experiment')}}
        </button>
        <button v-if="!current.imported && active(current)" class="button danger" @click="act('stop')" :disabled="busy||!connected||current.state?.status==='UNKNOWN'">{{t('停止','Stop')}}</button>
        <button v-if="!current.imported && ['STOPPED','FAILED'].includes(current.state?.status||'')" class="button" @click="act('resume')" :disabled="busy||!connected">{{t('续跑','Resume')}}</button>
        <ExperimentMenu :run="current" detail @trash="targets=[$event]" @action="act"/>
      </div>
    </header>
    <RecycleDialog v-model="targets"/>
    <div v-if="reindexing===current.id" class="empty" role="status">{{t('正在重建索引…','Rebuilding the index…')}}</div>
    <div v-else-if="positionFailed" class="notice warn row">
      <span class="grow">{{t('无法读取本机浏览位置。','Could not read the saved viewing position.')}}</span>
      <button class="link" @click="openPosition(current).catch(report)">{{t('重试','Retry')}}</button>
    </div>
    <template v-else-if="positionReady===current.id">
      <TabBar v-model="position.tab" :items="tabs" :label="label('detail')" class="experiment-tabs"/>
      <div v-if="positionNotice" class="notice warn row">
        <span class="grow">{{positionNotice}}</span>
        <button class="icon" :aria-label="t('关闭','Dismiss')" @click="positionNotice=''"><Icon name="close"/></button>
      </div>
      <p v-if="waitingForCandidate" class="notice">{{t('正在重建索引，已保留原来的候选位置。','Rebuilding the index. Your candidate selection is saved.')}}</p>
      <ResourceMonitor v-if="position.tab==='usage'" :run="current"/>
      <Logs v-else-if="position.tab==='logs'"/>
      <Viewer v-else-if="position.tab==='viewer'"/>
      <Analysis v-else-if="position.tab==='analysis'"/>
      <section class="card padded" v-else-if="position.tab==='files'">
        <ExperimentFiles :run="current" @logs="position.tab='logs'"/>
        <details class="space"><summary>{{t('版本与来源','Versions and provenance')}}</summary>
          <pre class="code">{{JSON.stringify({run_id:current.run_id, software:current.software,config_hash:current.config_hash,models:current.model_hashes},null,2)}}</pre>
        </details>
      </section>
      <section v-else class="card padded run-overview">
        <div class="row wrap">
          <h2>{{t('计算进度','Progress')}}</h2>
          <span class="grow"></span>
          <b>{{num(totals(current).attempted)}} / {{num(current.attempts)}}</b>
          <button class="button small" @click="position.tab='analysis'">{{label('analysis')}}<Icon name="right" :size="15"/></button>
        </div>
        <TargetSummary :generation="current.settings?.generation"/>
        <progress :value="totals(current).pct ?? undefined" max="100" :aria-label="current.name"></progress>
        <p class="muted space">{{ t('上次同步','Last synced') }} {{time(current.state?.updated)}} · {{num(current.systems.length)}} {{t('个体系','systems')}} · {{current.run_id}}</p>
        <p class="notice warn space" v-if="current.state?.scheduler_errors?.length">{{current.state.scheduler_errors.join(' · ')}}</p>
        <p class="notice warn space" v-else-if="current.state?.execution_pending && !active(current)">
          {{ t('计算进程或调度状态仍需确认，暂时不能移入回收站。','Waiting for workers and scheduler jobs to finish before moving to the recycle bin.') }}
        </p>
        <div class="notice warn space" v-if="current.state?.status==='DONE' && current.mode!=='generate' && !totals(current).converged">
          {{t('运行已达到停止条件，但没有收敛结构。请查看候选和日志。','The run finished without converged structures. Inspect candidates and logs.')}}
        </div>
        <AutomaticSummary v-if="current.resources?.automatic" :budget="current.resources" :run="current"/>
        <div class="filters inset"><input v-model="position.task_search" :placeholder="t('搜索体系','Find system')"></div>
        <div class="table-scroll limited">
          <table>
            <thead><tr><th>{{current.task_run?t('任务','Task'):t('体系','System')}}</th><th>Slurm</th><th>{{t('状态','Status')}}</th><th>{{t('已尝试','Attempted')}}</th><th>{{current.mode==='generate'?label('GENERATED'):t('收敛','Converged')}}</th><th>{{t('失败','Failed')}}</th><th>{{t('用时','Time')}} (s)</th><th></th></tr></thead>
            <tbody>
              <tr v-for="row in tasks" :key="row.formula||row.task_id">
                <td><button class="link" @click="showTask(row.formula||row.task_id||'')">{{row.formula||row.task_id}}</button></td><td>
                  <details v-if="row.job_ids && row.job_ids.length>1"><summary>{{row.job_ids.length}} {{t('个作业','jobs')}}</summary>{{row.job_ids.join(', ')}}</details>
                  <template v-else>{{row.job_id||'—'}} {{row.scheduler_state}}</template>
                </td>
                <td><Badge :state="row.status"/><small>{{row.reason || row.activity?.name}}</small></td><td>{{num(row.attempted)}}</td>
                <td>{{num(current.mode==='generate'?row.generated:row.converged)}}</td><td>{{num(row.failed)}}</td><td>{{fixed(row.wall_seconds,2)}}</td>
                <td><button class="link" @click="activeTask=row.formula||row.task_id||'';position.tab='logs'">{{t('日志','Logs')}}</button></td>
              </tr>
            </tbody>
          </table>
        </div>
        <details class="space"><summary>{{t('配置与版本','Configuration and versions')}}</summary>
          <pre class="code">{{JSON.stringify({settings:current.settings,run_dir:current.run_dir,software:current.software,config_hash:current.config_hash,models:current.model_hashes},null,2)}}</pre>
        </details>
      </section>
    </template>
    <div v-else class="empty">{{t('正在读取实验…','Opening experiment…')}}</div>
  </template>
</template>
