<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { api, ApiError, newId } from '../api'
import type { Bootstrap, Capabilities, Environment, NodeSnapshot } from '../api/types'
import { language, t } from '../locales'
import { capabilities, config, connect, connected, environment, failure, go, refresh, sshMessage, theme } from '../stores/workspace'
import NodePanel from './NodePanel.vue'
import ExecutionDefaults from './ExecutionDefaults.vue'
import Icon from './Icon.vue'

import InstallAssistant from './InstallAssistant.vue'
const installing=ref(false)
const interpreters=ref<string[]>([])
const props = defineProps<{ profile?: Environment; directory?:string }>()
const emit = defineEmits<{ close: [] }>()
const existing = props.profile?.host?.split('@') || []
const address = ref(existing.at(-1) || '')
const user = ref(existing.length > 1 ? existing[0] : '')
const name = ref(props.profile?.name || '')
const port = ref<number | ''>(props.profile?.port || '')
const aliases = ref<string[]>([])
const alias = ref('')
const step = ref(1)
const title = computed(() => [t('登录服务器','Sign in'), t('选择计算环境','Choose environment'), t('运行方式','Execution')])
const profile = ref(props.profile)
const node = shallowRef<NodeSnapshot>()
const paths = ref<string[]>([])
const choice = ref('')
const manual = ref(props.directory || '')
const caps = shallowRef<Capabilities>()
const busy = ref(false)
const native = computed(() => config.value?.desktop_ssh)
const attempt = ref('')
function login() {
  if (!native.value) return {}
  attempt.value = newId()
  return { attempt: attempt.value, language: language.value, theme: theme.value }
}
function cancel() {
  if (!profile.value || !attempt.value) return
  void api(`/environments/${profile.value.id}/connection/cancel`, { attempt: attempt.value })
    .catch(error => { problem.value = describe(error) })
}
function describe(error: unknown) {
  return error instanceof ApiError && error.sshError ? sshMessage(error.sshError) : String(error)
}
const problem = ref('')
const tested = ref(false)
let committed = false
let closed = false
const destination = computed(() => (user.value ? user.value + '@' : '') + address.value)
const path = computed(() => choice.value === '?' ? manual.value : choice.value)
const missingNodeResources = computed(() => step.value === 3 && !caps.value?.features?.includes('node_resources'))
onMounted(async () => {
  try { aliases.value = await api<string[]>('/ssh/aliases') }
  catch { aliases.value = [] }
})
function useAlias() {
  if (!alias.value) return
  address.value = alias.value
  user.value = port.value = ''
}
async function discardTrial() {
  if (props.profile || !profile.value || committed) return
  const id = profile.value.id
  profile.value = undefined
  await api(`/environments/${id}?temporary=true`, undefined, 'DELETE')
}
onBeforeUnmount(() => {
  closed = true
  cancel()
  void discardTrial().catch(() => { /* In-memory trials expire with the launcher. */ })
})
async function begin(direct = false) {
  if (busy.value) return
  problem.value = ''
  busy.value = true
  try {
    const identity = { name: name.value || address.value, host: destination.value, port: port.value === '' ? null : port.value }
    if (profile.value?.host !== identity.host || profile.value?.name !== identity.name || (profile.value?.port??null) !== identity.port) {
      await discardTrial()
      profile.value = await api<Environment>('/environments', { ...identity, temporary: true })
      if (closed) return await discardTrial()
    }
    const id = profile.value.id
    if (id === environment.value) {
      connected.value = false
      capabilities.value = undefined
    }
    if (direct) {
      caps.value = await api<Capabilities>(`/environments/${id}/check`, {direct_agent:true, ...login()})
      step.value = 3
    } else {
      const found = await api<{ node: NodeSnapshot; environments: string[]; interpreters?: string[] }>(`/environments/${id}/discover`, login())
      node.value = found.node
      paths.value = found.environments
      interpreters.value=found.interpreters||[]
      choice.value = paths.value.includes(profile.value.directory ?? '') ? profile.value.directory ?? '' : paths.value[0] ?? '?'
      if(manual.value)choice.value=paths.value.includes(manual.value)?manual.value:'?'
      step.value = 2
    }
  } catch (error) {
    tested.value = true
    problem.value = describe(error)
  } finally { busy.value = false; attempt.value = '' }
}
async function activate() {
  if (!profile.value) return
  busy.value = true
  problem.value = ''
  try {
    caps.value = await api<Capabilities>(`/environments/${profile.value.id}/check`, { directory: path.value, ...login() })
    profile.value.directory = path.value
    step.value = 3
  } catch (error) { problem.value = describe(error) }
  finally { busy.value = false; attempt.value = '' }
}
async function finish(saved: Environment) {
  committed = true
  config.value = await api<Bootstrap>('/environments')
  await connect(saved.id, false, caps.value)
  if (!connected.value) return
  go('environments')
  emit('close')
  await refresh(true)
}
function back() {
  if (step.value === 1) {
    failure.value = ''
    emit('close')
  } else {
    node.value = caps.value = undefined
    problem.value = ''
    step.value = 1
  }
}
</script>
<template>
  <InstallAssistant v-if="installing" :machine="destination||'SSH'" :directory="path" :paths="interpreters" @close="installing=false" @recheck="dir=>{installing=false;manual=dir;if(step===2||address)begin()}"/>
  <div class="ssh-setup" :class="{expanded:step>1}" data-test="ssh-wizard">
    <div class="card padded">
      <div class="row wrap">
        <button class="icon" :disabled="busy" @click="back" :title="t('返回','Back')"><Icon name="back"/></button>
        <h2>{{t('连接远程服务器','Connect to a server')}}</h2>
      </div>
      <ol class="setup-steps">
        <li v-for="(text,i) in title" :key="text" :class="{active:step===i+1, done:step>i+1}">
          <span>{{i+1}}</span>{{text}}
        </li>
      </ol>
      <form v-if="step===1" class="stack" @submit.prevent="begin()">
        <label v-if="aliases.length&&!props.profile">{{t('从 SSH 配置选择','Use an SSH alias')}}
          <select v-model="alias" @change="useAlias"><option value="">{{t('手动输入','Enter manually')}}</option>
            <option v-for="a in aliases" :key="a">{{a}}</option>
          </select>
        </label>
        <label>{{t('连接名称','Connection name')}}<input v-model.trim="name" maxlength="100" :disabled="!!props.profile" :placeholder="address||t('实验室集群','Lab cluster')"></label>
        <label>{{t('服务器地址或 SSH 别名','Host or SSH alias')}}<input v-model.trim="address" required maxlength="253" :disabled="!!props.profile" placeholder="cluster.example.edu"></label>
        <div class="fields">
          <label>{{t('用户名','Username')}}<input v-model.trim="user" :disabled="!!props.profile" :placeholder="t('沿用 SSH 配置','Use SSH config')" maxlength="64"></label>
          <label>{{t('端口','Port')}}<input type="number" min="1" max="65535" :disabled="!!props.profile" v-model.number="port" :placeholder="t('SSH 默认值（通常为 22）','SSH default (usually 22)')"></label>
        </div>
        <p v-if="native">{{t('免密登录会在后台完成。首次连接请向管理员核对指纹，仅在 CryoXplorer 的 SSH 弹窗中输入认证信息。','Key-based sign-in runs in the background. Verify new fingerprints with your administrator and enter credentials only in the native SSH dialog.')}}</p>
        <p v-else>{{t('系统 OpenSSH 自动选择认证方式。首次连接请在系统终端核对主机指纹，并且只在终端输入密码或验证码。','OpenSSH chooses authentication. Verify the first host fingerprint and enter passwords or codes only in the system terminal.')}}</p>
        <p v-if="native" class="muted">{{t('特殊认证方式可通过 CryoXplorer-SSH.cmd 启动。','For other authentication methods, start CryoXplorer-SSH.cmd.')}}</p>
        <p v-else class="muted">{{t('Windows 桌面版若未出现终端，请使用 CryoXplorer-SSH.cmd 启动。','If the desktop prompt is missing, start with CryoXplorer-SSH.cmd.')}}</p>
        <button class="button primary" :disabled="busy" data-test="discover"><Icon :name="busy?'refresh':'right'" :class="{spin:busy}"/>{{busy?(native?t('连接中…','Connecting…'):t('请查看 SSH 终端…','Check your terminal…')):t('测试连接','Test connection')}}</button>
        <button type="button" class="link" @click="installing=true">{{t('安装助手','Installation assistant')}}</button>
        <template v-if="tested">
          <p>{{t('请检查地址、主机指纹和系统 Python 3.8+。若服务器只有可用的 cryox 命令，可直接连接。','Check the host, fingerprint and system Python 3.8+. If cryox is on PATH, connect to it directly.')}}</p>
          <button type="button" class="button" :disabled="busy" @click="begin(true)">{{t('直接连接已有 Agent','Connect to existing agent')}}</button>
        </template>
      </form>
      <form v-else-if="step===2" class="stack" @submit.prevent="activate">
        <div class="row"><i class="dot live"></i><strong>{{profile?.name}}</strong><span class="muted">{{node?.host}}</span></div>
        <div v-if="!paths.length" class="notice warn">
          {{t('常见目录中没有可用的 cryox。可指定已有环境，或在 Linux 上准备计算端后重新检测。','No cryox found. Specify an existing environment or prepare the Linux core and scan again.')}}
          <p>{{t('请按安装包内 workbench.zh-CN.md 的“准备真实 Linux 计算环境”操作，在计算端运行 cryox agent --check 核对。','See “Prepare Linux for real calculations” in workbench.md in the client archive. Verify with cryox agent --check on the host.')}}</p>
        </div>
        <button type="button" class="button" @click="installing=true">{{t('安装助手','Installation assistant')}}</button>
        <label>{{t('已发现的环境','Discovered environments')}}
          <select v-model="choice">
            <option v-for="item in paths" :key="item" :value="item">{{item||t('系统默认环境（PATH）','System default (PATH)')}}</option>
            <option value="?">{{t('手动指定环境目录','Specify a directory')}}</option>
          </select>
        </label>
        <label v-if="choice==='?'">{{t('环境目录，需包含 bin/cryox','Environment containing bin/cryox')}}<input v-model.trim="manual" required maxlength="512" placeholder="~/.Structure-search"></label>
        <p class="muted">{{t('仅选择自己信任的环境。软件会运行该目录下的 cryox agent，不会安装或修改软件。','Select a trusted environment. CryoXplorer launches its agent without installing or changing software.')}}</p>
        <button class="button primary" :disabled="busy" data-test="use-environment">{{busy?t('检查中…','Checking…'):t('使用此环境','Use environment')}}<Icon name="right"/></button>
        <button type="button" class="link" :disabled="busy" @click="begin()">{{t('重新检测','Scan again')}}</button>
      </form>
      <template v-else-if="caps && profile">
        <div class="row wrap"><i class="dot live"></i><strong>{{profile.name}}</strong><span>Python {{caps.python}} · Core {{caps.core}}</span></div>
        <div class="chips space">
          <span v-for="tool in ['ap','airss.pl','buildcell','sbatch','squeue','sacct']" :key="tool" :class="{missing:!caps.tools[tool]}">{{tool}} {{caps.tools[tool]?'✓':'—'}}</span>
          <span :class="{missing:!caps.packages.airsspy}">AIRSSpy {{caps.packages.airsspy||'—'}}</span>
          <span :class="{missing:!caps.packages.symmetrix}">Symmetrix {{caps.packages.symmetrix||'—'}}</span>
          <span>MACE · {{Object.values(caps.models).filter(Boolean).length}}</span>
        </div>
        <p class="muted space">{{caps.workspace}}</p>
        <ExecutionDefaults :profile="profile" :capabilities="caps" wizard @saved="finish"/>
      </template>
      <button v-if="busy && attempt" type="button" class="link space" @click="cancel">{{t('取消连接','Cancel connection')}}</button>
      <p class="notice error space" role="alert" v-if="problem">{{problem}}</p>
    </div>
    <p v-if="missingNodeResources" class="notice warn">{{t('已连接缺少资源监控功能的 Agent。查看节点资源和监控新实验需要升级 Linux 计算端。','Connected to an agent without resource monitoring. Upgrade the Linux core for node resources and new recordings.')}}</p>
    <NodePanel v-else-if="profile&&step>1" :key="profile.id+step" :id="profile.id" :initial="step===2?node:undefined" :active="!busy"/>
  </div>
</template>
