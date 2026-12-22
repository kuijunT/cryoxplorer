<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import type { Environment, Bootstrap } from '../api/types'
import { capabilities, config, connect, connected, connecting, demo, environment, host, loadList, refresh, report } from '../stores/workspace'
import TabBar from '../components/TabBar.vue'
import { modules, type ModuleId } from '../modules'
import { returnToSetup } from '../stores/setup'
import { label, t } from '../locales'
import Icon from '../components/Icon.vue'
import SshWizard from '../components/SshWizard.vue'
import NodePanel from '../components/NodePanel.vue'
import ExecutionDefaults from '../components/ExecutionDefaults.vue'
import StorageLocations from '../components/StorageLocations.vue'
import EnvironmentChecks from '../components/EnvironmentChecks.vue'
import LocalSetup from '../components/LocalSetup.vue'
const section = ref<'common' | ModuleId>(returnToSetup.value?.environment === environment.value ? 'structure' : 'common')
const tabs = computed(() => [
  { key: 'common' as const, title: t('公共配置','Shared settings') },
  ...modules.map(m => ({ key: m.environment, title: label(m.id) })),
])
const wizard = ref(false)
const local=ref(false)
const directory=ref('')
function selectInstallation(path:string) {
  directory.value=path
  if(host.value?.kind==='ssh')setup(host.value)
  else local.value=true
}
const modern=computed(()=>connected.value&&!demo.value&&capabilities.value?.features?.includes('diagnostics'))
const profile = ref<Environment>()
function setup(entry?: Environment) {
  profile.value = entry
  wizard.value = true
}
function saved(entry: Environment) {
  if (host.value?.id === entry.id) {
    host.value.defaults = entry.defaults
    host.value.recent_slurm = entry.recent_slurm
  }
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
  <SshWizard v-if="wizard" :profile="profile" :directory="directory" @close="wizard=false;directory=''"/>
  <template v-else>
  <LocalSetup v-if="local" :directory="directory" @close="local=false;directory=''"/>
  <TabBar v-model="section" :items="tabs" :label="label('environments')"/>
  <template v-if="section==='structure'">
    <EnvironmentChecks v-if="modern" :key="environment" @select="selectInstallation"/>
    <section class="card padded" v-else-if="!demo && connected && capabilities">
    <p class="notice space">{{t('升级 Linux 计算端并重新连接后，可使用分类检查、结构生成器配置和弛豫模型配置。','Upgrade the Linux agent and reconnect to check dependencies and configure generators and relaxation models.')}}</p>
    <h3 class="section-title">{{t('本机或登录节点','Local or login host')}}</h3>
    <div class="chips"><span v-for="(ok,key) in capabilities.tools" :key="key" :class="{missing:!ok}">{{key}} {{ok?'✓':'—'}}</span></div>
    <dl><template v-for="(v,k) in capabilities.packages" :key="k"><dt>{{k}}</dt><dd>{{v||'—'}}</dd></template></dl>
    <h3>{{t('模型','Models')}}</h3>
    <div class="chips space"><span v-for="(ok,key) in capabilities.models" :key="key" :class="{missing:!ok}">{{key}} {{ok?'✓':'—'}}</span></div>
    </section>
    <section v-else class="card padded">
      <h2>{{t('结构搜索环境','Structure search environment')}}</h2>
      <p class="space muted">{{demo?t('演示环境使用模拟数据。请连接计算环境以配置结构生成器和弛豫模型。','Demo data is simulated. Connect a computing environment to configure generators and relaxation models.'):t('请先连接计算环境。','Connect a computing environment first.')}}</p>
      <button class="button space" @click="section='common'">{{t('前往公共配置','Open shared settings')}}</button>
    </section>
  </template>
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
        <div class="row wrap space">
          <button v-if="config?.environments.some(e=>e.kind==='local')" class="button" @click="local=true">{{t('选择本机环境 / 安装助手','Local environment / installation')}}</button>
          <button class="button primary" :disabled="connecting" @click="setup()"><Icon name="plus"/>{{t('添加 SSH 连接','Add SSH connection')}}</button>
        </div>
      </section>
    <details v-if="connected&&!demo" class="card padded space" open>
      <summary>{{t('存储管理','Storage management')}}</summary>
      <StorageLocations v-if="capabilities?.features?.includes('storage')" :key="environment"/>
      <p v-else class="muted">{{t('升级计算端并重新连接，即可管理存储位置。','Upgrade the computing agent and reconnect to manage storage locations.')}}</p>
    </details>
    <details class="card padded space" open>
      <summary>{{demo?t('演示环境','Demo mode'):host?.name}} · {{t('环境检查','Preflight')}}</summary>
      <template v-if="capabilities">
        <dl><dt>Core</dt><dd>{{capabilities.core}}</dd><dt>Python</dt><dd>{{capabilities.python}}</dd><dt>CPU</dt><dd>{{capabilities.cpus}}</dd>
          <dt>{{t('进程管理','Supervisor')}}</dt><dd>{{capabilities.supervisor}}</dd></dl>
        <code>{{capabilities.workspace}}</code>
        <p v-if="demo" class="notice space">{{t('演示环境是离线教学工作区。实验、焓值、晶体结构、节点和资源读数都是模拟数据。','This offline tutorial simulates experiments, enthalpies, crystals, nodes and resource readings.')}}</p>
        <template v-if="!demo">
          <button class="button space" @click="restore" :disabled="busy || !connected">{{t('恢复计算端实验登记','Restore experiment registrations')}}</button>
          <div class="notice warn space" v-if="skipped.length">
            <details><summary>{{t('部分登记无法恢复，请检查计算目录和身份。','Check directories and identities for skipped registrations.')}} ({{skipped.length}})</summary>
              <code v-for="row in skipped" :key="row.id">{{row.id}} · {{row.reason}}</code>
            </details>
          </div>
        </template>
      </template>
      <div v-else class="empty">{{ t('请选择环境并连接','Select an environment and connect') }}</div>
    </details>
    </div>
    <aside>
      <details v-if="host && (demo || capabilities?.features?.includes('node_resources'))" open>
        <summary>{{t('节点资源监控','Node resources')}}</summary>
        <NodePanel :id="host.id" :active="connected"/>
      </details>
      <p v-else-if="connected" class="notice warn">{{t('请升级 Linux 计算端至 0.2.0+workbench.2 以查看节点资源。','Upgrade the Linux core to 0.2.0+workbench.2 to see node resources.')}}</p>
      <details v-if="!demo && connected && host && capabilities" class="card padded space">
        <summary>{{t('默认执行方式与 Slurm 配额','Execution and Slurm defaults')}}</summary>
        <ExecutionDefaults :key="host.id" :profile="host" :capabilities="capabilities" @saved="saved"/>
      </details>
    </aside>
  </div>
  </template>
</template>
