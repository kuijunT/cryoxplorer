<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElDialog } from 'element-plus'
import Icon from './components/Icon.vue'
import ExperimentSearch from './components/ExperimentSearch.vue'
import RunSelect from './components/RunSelect.vue'
import type { Panel } from './api/types'
import { hint, label, language, t, time } from './locales'
import {
  capabilities, config, connect, connected, connecting, current, demo, environment, failure, go, host,
  initialize, panel, refresh, report, savePreferences, setTheme, statusText, theme, welcome, working,
} from './stores/workspace'
import Overview from './views/Overview.vue'
const Welcome = defineAsyncComponent(() => import('./views/Welcome.vue'))

const screens = {
  overview: Overview,
  experiments: defineAsyncComponent(() => import('./views/Experiments.vue')),
  new: defineAsyncComponent(() => import('./views/NewExperiment.vue')),
  analysis: defineAsyncComponent(() => import('./views/Analysis.vue')),
  viewer: defineAsyncComponent(() => import('./views/Viewer.vue')),
  environments: defineAsyncComponent(() => import('./views/Environments.vue')),
  templates: defineAsyncComponent(() => import('./views/Templates.vue')),
  logs: defineAsyncComponent(() => import('./views/Logs.vue')),
  settings: defineAsyncComponent(() => import('./views/Settings.vue')),
}
const nav: Panel[][] = [['overview', 'experiments', 'analysis', 'viewer'], ['environments', 'templates', 'logs'], ['settings']]
const narrow = window.matchMedia('(max-width: 1080px)')
const small = window.matchMedia('(max-width: 700px)')
const collapsed = ref(narrow.matches)
const mobile = ref(small.matches)
const menu = ref<HTMLButtonElement>()
const sidebar = ref<HTMLElement>()
const showHosts = ref(false)
const showSearch = ref(false)
const listKey = ref(0)
const ready = ref(false)
let ticker: number
const connection = computed(() => connecting.value ? t('连接中', 'Connecting') : demo.value
  ? t('演示环境', 'Demo mode') : host.value?.name || t('未连接', 'Disconnected'))
async function start() {
  try { await initialize() } catch (error) { report(error) }
  finally { ready.value = true }
}
async function switchHost(id: string) {
  showHosts.value = false
  go('overview')
  await connect(id)
  if (!connected.value) go('environments')
  else await refresh(true)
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
function navigate(name: Panel) {
  if (mobile.value && !collapsed.value) toggleMenu()
  go(name)
}
function openExperiment(id: string) {
  // A previous filter in Experiments should not hide the chosen search result.
  listKey.value++
  go('experiments', id)
}
function shortcut(event: KeyboardEvent) {
  if (event.isComposing || event.defaultPrevented || welcome.value) return
  if (mobile.value && !collapsed.value) {
    if (event.key === 'Escape') toggleMenu()
    return
  }
  if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'k' || !config.value) return
  event.preventDefault()
  if ([...document.querySelectorAll('[role="dialog"]')].some(dialog => dialog.getClientRects().length)) return
  showSearch.value = true
}
onMounted(() => {
  void start()
  narrow.addEventListener('change', resize)
  small.addEventListener('change', resize)
  window.addEventListener('keydown', shortcut)
  ticker = window.setInterval(() => {
    if (!document.hidden && !connecting.value && ready.value) void refresh()
  }, 5000)
})
onBeforeUnmount(() => {
  narrow.removeEventListener('change', resize)
  small.removeEventListener('change', resize)
  window.removeEventListener('keydown', shortcut)
  window.clearInterval(ticker)
})
</script>

<template>
  <Welcome v-if="welcome" @language="toggleLanguage"/>
  <div v-else class="workspace" :class="{collapsed}">
    <aside id="sidebar" ref="sidebar" class="rail" :inert="mobile && collapsed">
      <div class="rail-head">
        <button class="brand" @click="navigate('overview')" aria-label="CryoXplorer">
          <img src="/crystal.svg" alt=""><strong>CryoXplorer</strong>
        </button>
        <button v-if="mobile" class="icon close-menu" :aria-label="t('关闭菜单','Close menu')" @click="toggleMenu"><Icon name="close"/></button>
      </div>
      <nav v-for="(group,i) in nav" :key="i" :class="{ 'rail-bottom': i === 2 }">
        <small v-if="i<2">{{ i === 0 ? t('工作空间','Workspace') : t('管理','Manage') }}</small>
        <button v-for="name in group" :key="name" :class="{chosen: panel === name}" :aria-label="label(name)"
          :aria-current="panel === name ? 'page' : undefined" :title="label(name)" @click="navigate(name)">
          <Icon :name="name" :size="18"/><span>{{ label(name) }}</span>
          <span v-if="name === 'settings' && config" class="version">v{{ config.version }}</span>
        </button>
      </nav>
    </aside>
    <div v-if="mobile && !collapsed" class="scrim" @click="toggleMenu"></div>
    <div class="surface" :inert="mobile && !collapsed">
      <header class="toolbar">
        <button ref="menu" class="icon panel-toggle" :aria-label="t('切换侧栏','Toggle menu')" :aria-expanded="!collapsed" aria-controls="sidebar" @click="toggleMenu">
          <Icon name="menu" :size="19"/>
        </button>
        <span class="divider"></span>
        <button class="environment" @click="showHosts=true" :disabled="!config" :title="label('environments')">
          <i class="dot" :class="{live:connected}"></i><span>{{ connection }}</span><Icon name="down" :size="14"/>
        </button>
        <div class="grow"></div>
        <button class="search-trigger" :aria-label="t('搜索实验','Search experiments')" aria-keyshortcuts="Control+k Meta+k" @click="showSearch=true" :disabled="!config">
          <Icon name="search" :size="17"/><span>{{ t('搜索实验','Search experiments') }}</span><kbd>Ctrl K</kbd>
        </button>
        <span class="divider"></span>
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
        <div class="notice warn" v-if="ready && !connected && !connecting && config">
          <Icon name="clock"/><span>{{ statusText || t('未连接，正在查看上次缓存。','Offline. Displaying cached data.') }}</span>
          <button v-if="host?.kind==='ssh'" class="link" @click="switchHost(environment)">{{t('重新连接','Reconnect')}}</button>
          <button class="link" @click="go('environments')">{{ t('管理连接','Manage connections') }}</button>
        </div>
        <div v-if="!ready" class="empty"><Icon name="refresh" class="spin"/> {{ t('正在加载工作空间…','Opening workspace…') }}</div>
        <template v-else-if="config">
          <div class="screen-head">
            <div class="page-name">
              <h1>{{ label(panel) }}</h1>
              <p v-if="panel === 'overview'">
                {{ demo ? t('当前为演示数据，仅供体验','Sample data for exploration only') :
                  t('上次同步','Last synced') + ' ' + time(current?.state?.updated) }}
              </p>
            </div>
            <RunSelect v-if="['analysis','viewer','logs'].includes(panel)"/>
            <div class="actions" v-if="panel === 'overview' || panel === 'experiments'">
              <button class="button refresh" :disabled="working || !connected" @click="refresh(true)" :aria-label="t('刷新','Refresh')" :title="t('刷新','Refresh')">
                <Icon name="refresh" :class="{spin:working}" :size="16"/><span>{{ t('刷新','Refresh') }}</span>
              </button>
              <button class="button primary" :disabled="!capabilities || connecting" @click="go('new')">
                <Icon name="plus" :size="18"/>{{ label('new') }}
              </button>
            </div>
          </div>
          <div class="empty" v-if="panel==='new' && connecting">{{ connection }}</div>
          <component v-else :is="screens[panel]" :key="environment + panel + listKey" />
        </template>
      </main>
    </div>
    <ExperimentSearch v-model="showSearch" @choose="openExperiment"/>
    <ElDialog v-model="showHosts" :title="label('environments')" width="min(460px,94vw)" append-to-body>
      <button class="host-row" v-for="e in config?.environments" :key="e.id" @click="switchHost(e.id)" :disabled="connecting">
        <Icon :name="e.kind === 'ssh' ? 'environments' : 'desktop'"/>
        <strong>{{ e.kind === 'demo' ? t('演示环境','Demo mode') : e.name }}</strong>
        <span>{{ e.host || (e.kind === 'local' ? t('本机','Local') : t('模拟数据','Sample data')) }}</span>
        <Icon v-if="environment === e.id" name="check"/>
      </button>
      <button class="button space" @click="showHosts=false;go('environments')"><Icon name="plus"/>{{ t('管理连接','Manage connections') }}</button>
    </ElDialog>
  </div>
</template>
