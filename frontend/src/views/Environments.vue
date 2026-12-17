<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import type { Environment, Bootstrap } from '../api/types'
import { capabilities, config, connect, connected, connecting, demo, environment, host, loadList, refresh, report } from '../stores/workspace'
import { t } from '../locales'
import Icon from '../components/Icon.vue'
import SshWizard from '../components/SshWizard.vue'
import NodePanel from '../components/NodePanel.vue'
import ExecutionDefaults from '../components/ExecutionDefaults.vue'
const wizard = ref(false)
const profile = ref<Environment>()
function setup(entry?: Environment) {
  profile.value = entry
  wizard.value = true
}
function saved(entry: Environment) {
  if (host.value?.id === entry.id) host.value.defaults = entry.defaults
  ElMessage.success(t('默认配置已保存','Defaults saved'))
}
const busy = ref(false)
const skipped = ref<{ id: string; reason: string }[]>([])
async function choose(id: string) {
  skipped.value = []
  await connect(id)
  if (connected.value) await refresh(true)
}
async function restore() {
  busy.value = true
  try {
    const { count, skipped: errors } = await api<{ count: number; skipped: typeof skipped.value }>(`/environments/${environment.value}/restore`, {})
    skipped.value = errors
    await loadList()
    await refresh(true)
    ElMessage.success(t('已登记', 'Registered') + ' · ' + count)
  } catch (error) { report(error) }
  finally { busy.value = false }
}
async function remove(id: string) {
  if (!confirm(t('只移除本机连接配置？', 'Remove this local connection profile?'))) return
  try {
    await api(`/environments/${id}`, undefined, 'DELETE')
    config.value = await api<Bootstrap>('/environments')
    if (id === environment.value) await choose('demo')
  } catch (error) { report(error) }
}
</script>
<template>
  <SshWizard v-if="wizard" :profile="profile" @close="wizard=false"/>
  <div v-else class="environment-grid">
    <div>
      <section class="card padded">
        <h2>{{ t('已登记环境','Registered environments') }}</h2>
        <div v-for="e in config?.environments" :key="e.id" class="host-row">
          <Icon :name="e.kind==='ssh'?'environments':'desktop'"/>
          <div><b>{{e.kind==='demo'?t('演示环境','Demo mode'):e.name}}</b>
            <small>{{e.host||e.kind}}{{e.port?' · '+e.port:''}}</small>
            <small v-if="e.directory">{{e.directory}}</small></div>
          <span class="grow"></span>
          <i v-if="e.id===environment && connected" class="dot live"></i>
          <button class="button small" :disabled="connecting" @click="choose(e.id)">
            {{ connecting && environment===e.id?t('连接中…','Connecting…'):connected&&environment===e.id?t('重新检查','Recheck'):t('连接','Connect') }}
          </button>
          <button v-if="e.kind==='ssh'" class="icon" :disabled="connecting" :title="t('重新发现环境','Discover environments')" @click="setup(e)"><Icon name="settings"/></button>
          <button v-if="e.kind==='ssh'" class="icon" :disabled="connecting" :title="t('移除','Remove')" @click="remove(e.id)"><Icon name="trash"/></button>
        </div>
        <button class="button primary space" :disabled="connecting" @click="setup()"><Icon name="plus"/>{{t('添加 SSH 连接','Add SSH connection')}}</button>
      </section>
    <section class="card padded space">
      <h3>{{demo?t('演示环境','Demo mode'):host?.name}} · {{t('环境检查','Preflight')}}</h3>
      <template v-if="capabilities">
        <dl><dt>Core</dt><dd>{{capabilities.core}}</dd><dt>Python</dt><dd>{{capabilities.python}}</dd><dt>CPU</dt><dd>{{capabilities.cpus}}</dd>
          <dt>{{t('进程管理','Supervisor')}}</dt><dd>{{capabilities.supervisor}}</dd></dl>
        <code>{{capabilities.workspace}}</code>
        <p v-if="demo" class="notice space">{{t('演示环境是离线教学工作区。实验、焓值、晶体结构、节点和资源读数都是模拟数据。','This offline tutorial simulates experiments, enthalpies, crystals, nodes and resource readings.')}}</p>
        <template v-if="!demo">
          <h3 class="section-title">{{t('本机或登录节点','Local or login host')}}</h3>
          <div class="chips"><span v-for="(ok,key) in capabilities.tools" :key="key" :class="{missing:!ok}">{{key}} {{ok?'✓':'—'}}</span></div>
          <dl><template v-for="(v,k) in capabilities.packages" :key="k"><dt>{{k}}</dt><dd>{{v||'—'}}</dd></template></dl>
          <h3>{{t('模型','Models')}}</h3>
          <div class="chips space"><span v-for="(ok,key) in capabilities.models" :key="key" :class="{missing:!ok}">{{key}} {{ok?'✓':'—'}}</span></div>
          <button class="button space" @click="restore" :disabled="busy || !connected">{{t('恢复计算端实验登记','Restore experiment registrations')}}</button>
          <div class="notice warn space" v-if="skipped.length">
            <details><summary>{{t('部分登记无法恢复，请检查计算目录和身份。','Check directories and identities for skipped registrations.')}} ({{skipped.length}})</summary>
              <code v-for="row in skipped" :key="row.id">{{row.id}} · {{row.reason}}</code>
            </details>
          </div>
        </template>
      </template>
      <div v-else class="empty">{{ t('请选择环境并连接','Select an environment and connect') }}</div>
    </section>
    </div>
    <aside>
      <NodePanel v-if="host && (demo || capabilities?.features?.includes('node_resources'))" :id="host.id" :active="connected"/>
      <p v-else-if="connected" class="notice warn">{{t('请升级 Linux 计算端至 0.2.0+workbench.2 以查看节点资源。','Upgrade the Linux core to 0.2.0+workbench.2 to see node resources.')}}</p>
      <details v-if="!demo && connected && host && capabilities" class="card padded space">
        <summary>{{t('默认执行方式与 Slurm 配额','Execution and Slurm defaults')}}</summary>
        <ExecutionDefaults :profile="host" :capabilities="capabilities" @saved="saved"/>
      </details>
    </aside>
  </div>
</template>
