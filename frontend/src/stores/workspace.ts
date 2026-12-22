import { computed, ref, shallowRef, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api, ApiError, newId } from '../api'
import type { Bootstrap, Capabilities, Experiment, Panel, Settings, Theme } from '../api/types'
import { categories, methodByKey, methodTitle, runMethod } from '../components/methods'
import { hint, language, t } from '../locales'
import { loadSlurm } from './slurm'

import type { DetailTab } from '../modules'
import { closePosition, openPosition, position, positionReady } from './position'
export { candidateId, activeTask } from './position'

export const config = ref<Bootstrap>()
export const welcome = ref(false)
export const theme = ref<Theme>('light')
watch(theme, value => { document.documentElement.dataset.theme = value }, { immediate: true, flush: 'sync' })
export const environment = ref('demo')
export const host = computed(() => config.value?.environments.find(e => e.id === environment.value))
export const demo = computed(() => host.value?.kind === 'demo')
export const capabilities = shallowRef<Capabilities>()
export const panel = ref<Panel>('overview')
export const selected = ref('')
export const returnPanel = ref<'experiments' | 'structure'>('experiments')
export const binOrigin = ref<'experiments' | 'structure'>('experiments')
export const draft = shallowRef<Settings>()
export const initialMethod = ref('')
export const statusText = ref('')
export const connecting = ref(false)
export const connected = ref(false)
export const desktopSsh = computed(() => !!config.value?.desktop_ssh && host.value?.kind === 'ssh')
export const recovering = ref(false)
export const sshProblem = ref('')
const retryDelays = [3000, 10000, 30000]
let retryTimer: number | undefined
let generation = 0
let attempt = ''
export const failure = ref('')
export const rows = shallowRef<Experiment[]>([])
export const experiments = computed(() => rows.value.filter(e => e.environment === environment.value))
export const current = computed(() => experiments.value.find(e => e.id === selected.value) ?? (panel.value === 'detail' ? undefined : experiments.value[0]))
export const refreshKey = ref(0)
export const working = ref(false)
export const active = (row: Experiment) => ['PENDING', 'RUNNING', 'UNKNOWN'].includes(row.state?.status ?? 'UNKNOWN')
const terminal = (status: string) => ['DONE', 'FAILED', 'STOPPED'].includes(status)
const finishedJobs = new Set(['CANCELLED','COMPLETED','FAILED','NODE_FAIL','OUT_OF_MEMORY','TIMEOUT','BOOT_FAIL','DEADLINE','PREEMPTED','REVOKED'])
export const canRecycle = (row: Experiment) => !!row.state && terminal(row.state.status)
  && !row.state.execution_pending && !row.state.scheduler_errors?.length && row.state.tasks.every(task =>
    terminal(task.status) && (!task.job_id || finishedJobs.has(task.scheduler_state || '')))
export const runTitle = (row: Experiment) => t(...methodTitle(runMethod(row)))
export function matchesExperiment(row: Experiment, search: string) {
  const term = search.trim().toLowerCase()
  if (!term) return true
  const key = runMethod(row)
  const method = methodByKey(key)
  const group = method ? categories[method.group] : []
  return [row.name, row.id, row.run_id, row.generator, ...methodTitle(key), ...group, row.backend, ...row.systems]
    .join(' ').toLowerCase().includes(term)
}
export function totals(e: Experiment) {
  const tasks = e.state?.tasks || []
  const attempted = tasks.reduce((s, item) => s + item.attempted, 0)
  const converged = tasks.reduce((s, item) => s + item.converged, 0)
  const failed = tasks.reduce((s, item) => s + item.failed, 0)
  const pct = e.attempts ? Math.min(100, attempted * 100 / e.attempts) : null
  return { attempted, converged, failed, pct }
}

export function report(error: unknown) {
  failure.value = error instanceof Error ? error.message : String(error)
  ElMessage.error({ message: hint(failure.value), showClose: true, duration: 5000 })
}
export function openExperiment(id: string, tab?: DetailTab, candidate?: string) {
  const run = experiments.value.find(row => row.id === id)
  if (!run) return
  if (panel.value !== 'detail') returnPanel.value = panel.value === 'structure' ? 'structure' : 'experiments'
  draft.value = undefined
  failure.value = ''
  selected.value = id
  panel.value = 'detail'
  window.scrollTo(0, 0)
  if (positionReady.value === id && tab && !candidate) {
    position.tab = tab
    return
  }
  void openPosition(run, tab, candidate).catch(report)
}

export function go(page: Panel | 'analysis' | 'viewer' | 'logs', id?: string) {
  if (page === 'analysis' || page === 'viewer' || page === 'logs') {
    return openExperiment(id || current.value?.id || '', page)
  }
  if (page === 'detail' || (page === 'experiments' && id)) return openExperiment(id || selected.value)
  if (page === 'recycle') binOrigin.value = panel.value === 'structure' ? 'structure' : 'experiments'
  if (panel.value === 'detail') closePosition()
  if (page !== 'new') draft.value = undefined
  failure.value = ''
  panel.value = page
  window.scrollTo(0, 0)
}
export function create(settings?: Settings, method = '') {
  initialMethod.value = method
  draft.value = settings ? JSON.parse(JSON.stringify(settings)) : undefined
  go('new')
}

export async function loadList() {
  rows.value = await api<Experiment[]>('/experiments')
  if (!experiments.value.some(e => e.id === selected.value)) {
    if (panel.value === 'detail') go(returnPanel.value)
    selected.value = experiments.value[0]?.id || ''
  }
}
export async function savePreferences() {
  if (welcome.value) return
  const settings = config.value?.settings
  const saved = desktopSsh.value && !connected.value ? settings?.environment : environment.value
  await api('/preferences', {
    language: language.value, environment: saved, theme: theme.value,
    ...(config.value?.desktop_ssh ? { auto_connect: settings?.auto_connect, auto_reconnect: settings?.auto_reconnect } : {}),
  })
  if (settings && saved) settings.environment = saved
}

export async function savePins(key: string, pins?: string[]) {
  if (!config.value) return
  const settings = config.value.settings
  const updated = { ...settings.pinned }
  if (pins) updated[key] = pins
  else delete updated[key]
  await api('/preferences', {
    language: language.value, environment: host.value?.temporary || (desktopSsh.value && !connected.value) ? settings.environment : environment.value,
    theme: theme.value, pinned: updated,
  })
  settings.pinned = updated
}

export function setTheme(value: Theme) {
  theme.value = value
  void savePreferences().catch(report)
}

export function sshMessage(reason: string) {
  switch (reason) {
    case 'authentication': return t('登录未通过。请核对用户名、密钥和认证信息后再试。','Sign-in failed. Check your username, key and credentials before trying again.')
    case 'login_required': return t('需要身份验证。点击登录，通过 OpenSSH 完成验证。', 'Sign in to authenticate with OpenSSH.')
    case 'host_changed': return t('服务器身份已变化，已阻止连接。请联系管理员核对主机密钥。', 'Server identity changed. Connection blocked. Check the host key with your administrator.')
    case 'host_unknown': return t('主机尚未受信任。请在计算环境中重新发现服务器并核对指纹。', 'Use discovery in Environments to verify the server fingerprint.')
    case 'cancelled': return t('已取消连接。','Connection cancelled.')
    case 'helper': return t('请检查桌面安装包和 OpenSSH 版本，或通过 CryoXplorer-SSH.cmd 登录。','Check the desktop installation and OpenSSH version, or use CryoXplorer-SSH.cmd.')
    case 'agent': return t('请检查系统 OpenSSH、远程计算环境和 cryox 命令。','Check OpenSSH, the remote environment and the cryox command.')
    default: return t('连接中断，正在显示本地缓存。','Disconnected. Showing cached results.')
  }
}

export function cancelConnection() {
  generation++
  window.clearTimeout(retryTimer)
  const pending = attempt
  attempt = ''
  connecting.value = recovering.value = false
  sshProblem.value = 'cancelled'
  if (pending) void api(`/environments/${environment.value}/connection/cancel`, { attempt: pending }).catch(report)
}

export async function setRemotePreference(key: 'auto_connect' | 'auto_reconnect', enabled: boolean) {
  if (!config.value) return
  const settings = config.value.settings
  const before = settings[key]
  settings[key] = enabled
  try {
    await savePreferences()
    if (key === 'auto_reconnect' && !enabled && recovering.value) cancelConnection()
  } catch (error) {
    settings[key] = before
    report(error)
  }
}

function disconnected(reason: string, retry = 0) {
  connected.value = false
  connecting.value = recovering.value = false
  sshProblem.value = reason
  if (reason !== 'network' || config.value?.settings.auto_reconnect === false || retry >= retryDelays.length) return
  connecting.value = recovering.value = true
  const version = generation
  retryTimer = window.setTimeout(() => {
    if (version === generation) void connect(environment.value, true, undefined, retry + 1)
  }, retryDelays[retry])
}

export async function reconnect() {
  await connect(environment.value)
  if (connected.value) await refresh(true)
}

export async function connect(id: string, automatic = false, checked?: Capabilities, retry = 0) {
  window.clearTimeout(retryTimer)
  if (attempt) cancelConnection()
  const version = ++generation
  const preserve = id === environment.value && (desktopSsh.value || panel.value === 'detail')
  environment.value = id
  sshProblem.value = statusText.value = ''
  if (!preserve) {
    closePosition()
    selected.value = failure.value = ''
    capabilities.value = undefined
  }
  connecting.value = connected.value = recovering.value = false
  const native = desktopSsh.value
  if (automatic && host.value?.kind === 'ssh' && (!native || config.value?.settings.auto_connect === false && !retry)) {
    statusText.value = t('在计算环境中连接 SSH', 'Connect in Environments')
    return
  }
  connecting.value = true
  recovering.value = !!retry
  attempt = native && !checked ? newId() : ''
  try {
    const options = attempt ? { attempt, silent: automatic } : {}
    const result = checked ?? await api<Capabilities>(`/environments/${id}/check`, options)
    if (version !== generation) return
    attempt = ''
    capabilities.value = result
    connected.value = true
    if (result.tools.sbatch || result.slurm_only) void loadSlurm(id, result)
    connecting.value = recovering.value = false
    await loadList()
    if (version !== generation) return
    welcome.value = false
    if (!automatic) await savePreferences()
    if (retry && version === generation) await refresh(true)
  } catch (error) {
    if (version !== generation) return
    attempt = ''
    connecting.value = recovering.value = false
    if (native && !connected.value) {
      const reason = error instanceof ApiError ? error.sshError : undefined
      disconnected(automatic && reason === 'authentication' ? 'login_required' : reason || 'agent', retry)
      if (!reason) statusText.value = String(error)
    } else {
      statusText.value = String(error)
      report(error)
    }
  }
}

export async function refresh(manual = false, onlyId = '') {
  if (working.value || !connected.value) return
  working.value = true
  const env = environment.value
  const version = generation
  const issues: string[] = []
  try {
    // Poll only the local SSH process, including hosts with no running experiments.
    if (desktopSsh.value) {
      const state = await api<{ connected: boolean; ssh_error?: string }>(`/environments/${env}/connection`)
      if (version !== generation || !connected.value) return
      if (!state.connected) return disconnected(state.ssh_error || 'network')
    }
    for (const e of experiments.value) {
      if (onlyId && e.id !== onlyId) continue
      if (!active(e) && !e.incomplete && !e.state?.execution_pending && !(manual && e.id === current.value?.id)) continue
      if (version !== generation || env !== environment.value) break
      try {
        const item = await api<Experiment>(`/experiments/${e.id}/status`)
        if (version !== generation || env !== environment.value) return
        rows.value = rows.value.map(old => old.id === item.id ? item : old)
        if (e.id === current.value?.id) refreshKey.value++
      } catch (error) {
        if (!(error instanceof ApiError) || [401, 502].includes(error.status)) throw error
        issues.push(e.name + ' · ' + error.message)
      }
    }
    if (version !== generation || env !== environment.value) return
    if (issues.length && (manual || failure.value !== issues.join(' / '))) report(issues.join(' / '))
    if (manual) {
      await loadList()
      if (!issues.length) failure.value = ''
    }
  } catch (error) {
    if (version === generation && env === environment.value) {
      if (desktopSsh.value && error instanceof ApiError && error.status === 502) {
        return disconnected(error.sshError || 'network')
      }
      statusText.value = String(error)
      if (!(error instanceof ApiError) || [401, 502].includes(error.status)) connected.value = false
      report(error)
    }
  } finally {
    working.value = false
  }
}

export async function initialize() {
  config.value = await api<Bootstrap>('/environments')
  language.value = config.value.settings.language
  theme.value = config.value.settings.theme === 'dark' ? 'dark' : 'light'
  welcome.value = !!config.value.first_launch
  if (welcome.value) return
  await loadList()
  const id = config.value.settings.environment
  const starting = connect(id, true)
  if (desktopSsh.value) {
    // Cached experiments and the cancel action remain accessible during startup.
    void starting.then(() => { if (connected.value && environment.value === id) void refresh(true) }).catch(report)
    return
  }
  await starting
  if (connected.value && !demo.value) await refresh(true)
}
