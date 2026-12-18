import { computed, ref, shallowRef, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api, ApiError } from '../api'
import type { Bootstrap, Capabilities, Experiment, Panel, Settings, Theme } from '../api/types'
import { categories, methodByKey, methodTitle, runMethod } from '../components/methods'
import { hint, language, t } from '../locales'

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
export const draft = shallowRef<Settings>()
export const initialMethod = ref('')
export const statusText = ref('')
export const connecting = ref(false)
export const connected = ref(false)
export const failure = ref('')
export const rows = shallowRef<Experiment[]>([])
export const experiments = computed(() => rows.value.filter(e => e.environment === environment.value))
export const current = computed(() => experiments.value.find(e => e.id === selected.value) ?? experiments.value[0])
export const refreshKey = ref(0)
export const candidateId = ref('')
export const activeTask = ref('')
export const working = ref(false)
watch(selected, () => {
  candidateId.value = ''
  activeTask.value = ''
}, { flush: 'sync' })
export const active = (row: Experiment) => ['PENDING', 'RUNNING', 'UNKNOWN'].includes(row.state?.status ?? 'UNKNOWN')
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
export function go(page: Panel, id?: string) {
  if (id) selected.value = id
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
  if (!experiments.value.some(e => e.id === selected.value)) selected.value = experiments.value[0]?.id || ''
}
export async function savePreferences() {
  if (welcome.value) return
  await api('/preferences', { language: language.value, environment: environment.value, theme: theme.value })
}

export async function savePins(key: string, pins?: string[]) {
  if (!config.value) return
  const settings = config.value.settings
  const updated = { ...settings.pinned }
  if (pins) updated[key] = pins
  else delete updated[key]
  await api('/preferences', {
    language: language.value, environment: host.value?.temporary ? settings.environment : environment.value,
    theme: theme.value, pinned: updated,
  })
  settings.pinned = updated
}

export function setTheme(value: Theme) {
  theme.value = value
  void savePreferences().catch(report)
}

export async function connect(id: string, automatic = false, checked?: Capabilities) {
  environment.value = id
  selected.value = candidateId.value = activeTask.value = failure.value = statusText.value = ''
  capabilities.value = undefined
  connected.value = false
  if (automatic && host.value?.kind === 'ssh') {
    statusText.value = t('在计算环境中连接 SSH', 'Connect in Environments')
    return
  }
  connecting.value = true
  try {
    const result = checked ?? await api<Capabilities>(`/environments/${id}/check`, {})
    if (id !== environment.value) return
    capabilities.value = result
    connected.value = true
    await loadList()
    welcome.value = false
    if (!automatic) await savePreferences()
  } catch (error) {
    statusText.value = String(error)
    report(error)
  } finally {
    connecting.value = false
  }
}

export async function refresh(manual = false) {
  if (working.value || !connected.value) return
  working.value = true
  const env = environment.value
  const issues: string[] = []
  try {
    for (const e of experiments.value) {
      if (!active(e) && !e.incomplete && !(manual && e.id === current.value?.id)) continue
      if (env !== environment.value) break
      try {
        const item = await api<Experiment>(`/experiments/${e.id}/status`)
        if (env !== environment.value) return
        rows.value = rows.value.map(old => old.id === item.id ? item : old)
        if (e.id === current.value?.id) refreshKey.value++
      } catch (error) {
        if (!(error instanceof ApiError) || [401, 502].includes(error.status)) throw error
        issues.push(e.name + ' · ' + error.message)
      }
    }
    if (env !== environment.value) return
    if (issues.length && (manual || failure.value !== issues.join(' / '))) report(issues.join(' / '))
    if (manual) {
      await loadList()
      if (!issues.length) failure.value = ''
    }
  } catch (error) {
    if (env === environment.value) {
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
  await connect(config.value.settings.environment, true)
  if (connected.value && !demo.value) await refresh(true)
}
