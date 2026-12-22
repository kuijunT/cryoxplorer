<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElDialog } from 'element-plus'
import Icon from './components/Icon.vue'
import ExperimentSearch from './components/ExperimentSearch.vue'
import TabBar from './components/TabBar.vue'
import { modules, moduleOf } from './modules'
import type { Panel } from './api/types'
import { hint, label, language, t, time } from './locales'
import {
  cancelConnection, capabilities, config, connect, connected, connecting, current, demo, desktopSsh, environment, experiments, failure, go, host,
  reconnect, recovering, sshMessage, sshProblem,
  initialize, panel, refresh, report, savePreferences, setTheme, statusText, theme, welcome, working,
} from './stores/workspace'
import Overview from './views/Overview.vue'
const Welcome = defineAsyncComponent(() => import('./views/Welcome.vue'))

const screens = {
  overview: Overview,
  experiments: defineAsyncComponent(() => import('./views/Experiments.vue')),
  new: defineAsyncComponent(() => import('./views/NewExperiment.vue')),
  detail: defineAsyncComponent(() => import('./views/ExperimentDetail.vue')),
  structure: defineAsyncComponent(() => import('./views/Experiments.vue')),
  recycle: defineAsyncComponent(() => import('./views/RecycleBin.vue')),
  environments: defineAsyncComponent(() => import('./views/Environments.vue')),
  templates: defineAsyncComponent(() => import('./views/Templates.vue')),
  settings: defineAsyncComponent(() => import('./views/Settings.vue')),
}
const single = modules.length === 1
const business = computed(() => single ? undefined : modules.find(m => [m.list, m.templates].includes(panel.value)))
const moduleTabs = computed(() => business.value ? [
  { key: business.value.list, title: label('experimentList') },
  { key: business.value.templates, title: label('templates') },
] : [])
const moduleView = computed({ get: () => panel.value, set: (page: Panel) => go(page) })
const pages: Panel[] = ['overview', 'experiments', ...(single ? [modules[0].templates] : modules.map(m => m.list))]
const system: Panel[] = ['environments', 'settings']
const canCreate = computed(() => !!capabilities.value && connected.value && !connecting.value)
const screen = ref<{ overlay?: boolean; requestLeave?: (proceed: () => void) => void }>()
const historyGroups = computed(() => {
  const byId = new Map(experiments.value.map(run => [run.id, run]))
  const sorted = [...byId.values()].sort((a, b) => b.created.localeCompare(a.created))
  return [
    { id: 'running', title: t('正在运行', 'Running'), runs: sorted.filter(run => run.state?.status === 'RUNNING') },
    { id: 'recent', title: t('最近实验', 'Recent experiments'), runs: sorted.filter(run => run.state?.status !== 'RUNNING').slice(0, 8) },
  ].filter(group => group.runs.length)
})
const narrow = window.matchMedia('(max-width: 1080px)')
const small = window.matchMedia('(max-width: 700px)')
const collapsed = ref(narrow.matches)
const mobile = ref(small.matches)
const menu = ref<HTMLButtonElement>()
const sidebar = ref<HTMLElement>()
const showHosts = ref(false)
const showProblem = ref(false)
const identityWarning = computed(() => ['host_changed', 'host_unknown'].includes(sshProblem.value))
const needsLogin = computed(() => ['authentication', 'login_required'].includes(sshProblem.value))
const connectionLabel = computed(() => {
  if (!desktopSsh.value || connected.value) return ''
  if (recovering.value) return t('重新连接中…', 'Reconnecting…')
  if (connecting.value) return t('连接中…', 'Connecting…')
  if (identityWarning.value) return t('身份待核对', 'Verify host')
  if (sshProblem.value === 'login_required') return t('需要登录', 'Sign in required')
  if (needsLogin.value) return t('登录失败', 'Login failed')
  if (sshProblem.value === 'cancelled') return t('已取消', 'Cancelled')
  if (sshProblem.value === 'agent' || sshProblem.value === 'helper') return t('连接失败', 'Connection failed')
  return t('已断开', 'Disconnected')
})
const explain = computed(() => identityWarning.value || ['authentication', 'agent', 'helper'].includes(sshProblem.value))
const showSearch = ref(false)
const ready = ref(false)
let ticker: number
const connection = computed(() => desktopSsh.value ? host.value?.name : connecting.value ? t('连接中', 'Connecting') : demo.value
  ? t('演示环境', 'Demo mode') : host.value?.name || t('未连接', 'Disconnected'))
async function start() {
  try { await initialize() } catch (error) { report(error) }
  finally { ready.value = true }
}
function leaveEditor(proceed: () => void) {
  if (panel.value === 'new' && screen.value?.requestLeave) screen.value.requestLeave(proceed)
  else proceed()
}
function switchHost(id: string) {
  showHosts.value = false
  if (id === environment.value && (desktopSsh.value || (panel.value === 'new' && connected.value))) {
    if (!connected.value) void reconnect()
    return
  }
  leaveEditor(async () => {
    go('overview')
    await connect(id)
    if (connected.value) await refresh(true)
    else if (!desktopSsh.value) go('environments')
  })
}
function toggleLanguage() {
  language.value = language.value === 'zh' ? 'en' : 'zh'
  void savePreferences().catch(report)
}
function resize() {
  mobile.value = small.matches
  collapsed.value = narrow.matches
}
function toggleMenu() {
  collapsed.value = !collapsed.value
  if (mobile.value) void nextTick(() => {
    if (collapsed.value) menu.value?.focus()
    else sidebar.value?.querySelector<HTMLButtonElement>('nav button[aria-current],.close-menu')?.focus()
  })
}
function navigate(name: Panel, id?: string) {
  if (mobile.value && !collapsed.value) toggleMenu()
  if (id && panel.value === 'detail' && current.value?.id === id) return
  if (name !== panel.value || id) leaveEditor(() => go(name, id))
}
function search() {
  if (mobile.value && !collapsed.value) toggleMenu()
  showSearch.value = true
}
function shortcut(event: KeyboardEvent) {
  if (event.isComposing || event.defaultPrevented || welcome.value) return
  if (mobile.value && !collapsed.value) {
    if (event.key === 'Escape') toggleMenu()
    return
  }
  if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'k' || !config.value) return
  event.preventDefault()
  if ([...document.querySelectorAll('[role="dialog"]:not([aria-modal="false"])')].some(dialog => dialog.getClientRects().length)) return
  search()
}
onMounted(() => {
  void start()
  narrow.addEventListener('change', resize)
  small.addEventListener('change', resize)
  window.addEventListener('keydown', shortcut)
  ticker = window.setInterval(() => {
    if ((!document.hidden || desktopSsh.value) && !connecting.value && ready.value) void refresh()
  }, 5000)
})
onBeforeUnmount(() => {
  narrow.removeEventListener('change', resize)
  small.removeEventListener('change', resize)
  window.removeEventListener('keydown', shortcut)
  window.clearInterval(ticker)
  if (desktopSsh.value && connecting.value) cancelConnection()
})
</script>

<template>
  <Welcome v-if="welcome" @language="toggleLanguage"/>
  <div v-else class="workspace" :class="{collapsed}">
    <aside id="sidebar" ref="sidebar" class="rail" :inert="(mobile && collapsed) || screen?.overlay">
      <div class="rail-head">
        <button class="brand" @click="navigate('overview')" aria-label="CryoXplorer">
          <img src="/crystal.svg" alt=""><strong>CryoXplorer</strong>
        </button>
        <button v-if="mobile" class="icon close-menu" :aria-label="t('关闭菜单','Close menu')" @click="toggleMenu"><Icon name="close"/></button>
      </div>
      <nav :aria-label="t('工作空间','Workspace')">
        <button data-nav="new" :disabled="!canCreate" :aria-label="label('new')" :title="label('new')"
          :aria-current="panel==='new'?'page':undefined" @click="navigate('new')">
          <Icon name="plus" :size="19"/><span>{{label('new')}}</span>
        </button>
        <button class="search-trigger" :aria-label="t('搜索实验','Search experiments')" aria-keyshortcuts="Control+k Meta+k"
          :title="t('搜索实验','Search experiments')" :disabled="!config" @click="search">
          <Icon name="search"/><span>{{ t('搜索实验','Search experiments') }}</span><kbd>Ctrl K</kbd>
        </button>
        <button v-for="name in pages" :key="name" :data-nav="name" :aria-label="label(name)" :title="label(name)"
          :aria-current="panel===name?'page':undefined" @click="navigate(name)"
          :class="{chosen:panel==='recycle' && name==='experiments' || business?.list===name ||
            (panel==='detail' && !single && moduleOf(current)?.list===name)}">
          <Icon :name="modules.find(m => m.list===name)?.icon ?? name"/><span>{{label(name)}}</span>
        </button>
      </nav>
      <nav v-if="!collapsed && historyGroups.length" class="rail-history" :aria-label="t('实验历史','Experiment history')">
        <section v-for="group in historyGroups" :key="group.id" :data-history="group.id">
          <h2>{{group.title}}</h2>
          <button v-for="run in group.runs" :key="run.id" :title="run.name + ' · ' + label(run.state?.status) + ' · ' + time(run.created)"
            :aria-current="panel==='detail' && current?.id===run.id?'page':undefined" @click="navigate('experiments',run.id)">
            <i v-if="group.id==='running'" class="dot live"></i><span>{{run.name}}</span>
          </button>
        </section>
      </nav>
      <nav class="rail-bottom" :aria-label="t('系统','System')">
        <button v-for="name in system" :key="name" :data-nav="name" :aria-label="label(name)" :title="label(name)"
          :aria-current="panel===name?'page':undefined" @click="navigate(name)">
          <Icon :name="name"/><span>{{label(name)}}</span>
          <span v-if="name==='settings' && config" class="version">v{{config.version}}</span>
        </button>
      </nav>
    </aside>
    <div v-if="mobile && !collapsed" class="scrim" @click="toggleMenu"></div>
    <div class="surface" :inert="mobile && !collapsed">
      <header class="toolbar" :inert="screen?.overlay">
        <button ref="menu" class="icon panel-toggle" :aria-label="t('切换侧栏','Toggle menu')" :aria-expanded="!collapsed" aria-controls="sidebar" @click="toggleMenu">
          <Icon name="menu" :size="19"/>
        </button>
        <span class="divider"></span>
        <button class="environment" @click="showHosts=true" :disabled="!config" :title="label('environments')">
          <i class="dot" :class="{live:connected, pending:desktopSsh && connecting, problem:desktopSsh && !connecting && explain}"></i>
          <span>{{ connection }}</span>
          <small v-if="connectionLabel" aria-live="polite">· {{connectionLabel}}</small>
          <Icon name="down" :size="14"/>
        </button>
        <template v-if="desktopSsh && !connected">
          <button v-if="connecting" class="link ssh-action" @click="cancelConnection">{{t('取消','Cancel')}}</button>
          <button v-else-if="explain" class="link ssh-action" @click="showProblem=true">{{t('查看原因','Details')}}</button>
          <button v-else class="link ssh-action" @click="reconnect">{{needsLogin?t('登录','Sign in'):t('重新连接','Reconnect')}}</button>
        </template>
        <div class="grow"></div>
        <button v-if="mobile" class="icon" :aria-label="t('搜索实验','Search experiments')" :disabled="!config" @click="search">
          <Icon name="search"/>
        </button>
        <button class="icon theme-toggle" @click="setTheme(theme==='dark'?'light':'dark')" :disabled="!config"
          :title="theme==='dark' ? t('切换到浅色','Switch to light mode') : t('切换到深色','Switch to dark mode')">
          <Icon :name="theme==='dark'?'light':'dark'" :size="18"/>
        </button>
        <button class="language" @click="toggleLanguage" :disabled="!config" :title="language === 'zh' ? 'English' : '简体中文'">
          <Icon name="globe" :size="17"/>{{ language === 'zh' ? 'EN' : '中文' }}
        </button>
      </header>
      <main :class="'page-'+panel">
        <div class="notice error" role="alert" v-if="failure">
          <Icon name="alert"/><div><b>{{ hint(failure) }}</b><div>{{ failure }}</div></div>
          <button class="icon" :aria-label="t('关闭','Close')" @click="failure=''"><Icon name="close"/></button>
        </div>
        <div class="notice warn" v-if="ready && !connected && !connecting && config && !desktopSsh">
          <Icon name="clock"/><span>{{ statusText || t('未连接，正在查看上次缓存。','Offline. Displaying cached data.') }}</span>
          <button v-if="host?.kind==='ssh'" class="link" @click="switchHost(environment)">{{t('重新连接','Reconnect')}}</button>
          <button class="link" @click="navigate('environments')">{{ t('管理连接','Manage connections') }}</button>
        </div>
        <div v-if="!ready" class="empty"><Icon name="refresh" class="spin"/> {{ t('正在加载工作空间…','Opening workspace…') }}</div>
        <template v-else-if="config">
          <div v-if="panel!=='detail' && panel!=='new'" class="screen-head">
            <div class="page-name">
              <h1>{{ label(business?.id ?? panel) }}</h1>
              <p v-if="panel === 'overview'">
                {{ demo ? t('当前为演示数据，仅供体验','Sample data for exploration only') :
                  t('上次同步','Last synced') + ' ' + time(current?.state?.updated) }}
              </p>
            </div>
            <div class="actions" v-if="['overview','experiments','structure'].includes(panel)">
              <button v-if="panel !== 'overview'" class="button" @click="go('recycle')">
                <Icon name="trash" :size="16"/>{{label('recycle')}}
              </button>
              <button class="button refresh" :disabled="working || !connected" @click="refresh(true)" :aria-label="t('刷新','Refresh')" :title="t('刷新','Refresh')">
                <Icon name="refresh" :class="{spin:working}" :size="16"/><span>{{ t('刷新','Refresh') }}</span>
              </button>
              <button v-if="mobile" class="button primary" :disabled="!canCreate" @click="navigate('new')">
                <Icon name="plus" :size="18"/>{{ label('new') }}
              </button>
            </div>
          </div>
          <TabBar v-if="business" v-model="moduleView" :label="label(business.id)" :items="moduleTabs"/>
          <div class="empty" v-if="panel==='new' && connecting && !capabilities">{{ connection }}</div>
          <component v-else ref="screen" :is="screens[panel]" :key="environment + panel + (panel==='detail' ? current?.id : '')" />
        </template>
      </main>
    </div>
    <ExperimentSearch v-model="showSearch" @choose="navigate('experiments',$event)"/>
    <ElDialog v-model="showProblem" :title="host?.name + ' · ' + connectionLabel" width="min(440px,94vw)" append-to-body>
      <p>{{statusText || sshMessage(sshProblem)}}</p>
      <div class="row space">
        <button class="button" @click="showProblem=false;navigate('environments')">{{t('管理连接','Manage connections')}}</button>
        <button v-if="!identityWarning" class="button primary" @click="showProblem=false;reconnect()">{{needsLogin?t('登录','Sign in'):t('重新连接','Reconnect')}}</button>
      </div>
    </ElDialog>
    <ElDialog v-model="showHosts" :title="label('environments')" width="min(460px,94vw)" append-to-body>
      <button class="host-row" v-for="e in config?.environments" :key="e.id" @click="switchHost(e.id)" :disabled="connecting">
        <Icon :name="e.kind === 'ssh' ? 'environments' : 'desktop'"/>
        <strong>{{ e.kind === 'demo' ? t('演示环境','Demo mode') : e.name }}</strong>
        <span>{{ e.host || (e.kind === 'local' ? t('本机','Local') : t('模拟数据','Sample data')) }}</span>
        <Icon v-if="environment === e.id" name="check"/>
      </button>
      <button class="button space" @click="showHosts=false;navigate('environments')"><Icon name="plus"/>{{ t('管理连接','Manage connections') }}</button>
    </ElDialog>
  </div>
</template>
