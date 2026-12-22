import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import type { Candidate, Experiment, FileLocation, Group } from '../api/types'
import { t } from '../locales'
import type { DetailTab } from '../modules'

type Position = {
  tab: DetailTab
  task: string
  composition: string
  selection: Pick<Candidate, 'task' | 'attempt' | 'checksum'> | null
  search: string
  task_search: string
  order: 'formula' | 'count'
  group_page: number
  view: string
  failure_view: string
  top_n: number
  window: number | null
  offset: number
  table_scroll: number
  chart: 'table' | 'points' | 'distribution' | 'trend'
  viewer_repeat: number
  viewer_box: boolean
  viewer_frame: number | null
  viewer_metric: 'energy' | 'fmax' | 'volume'
  resource_task: string
  resource_period: number | null
  log_search: string
  log_level: string
  log_date: string
  log_kind: string
  log_part: number
  file: FileLocation | null
}

type Saved = { view: Position | null; candidate_id: string | null; incomplete: boolean }

function defaults(run?: Experiment): Position {
  return {
    tab: 'overview', task: run?.task_run ? run.systems[0] : '', composition: '', selection: null,
    search: '', task_search: '', order: run?.task_run ? 'count' : 'formula', group_page: 0,
    view: run?.mode === 'generate' ? 'GENERATED' : 'ranked', failure_view: 'all', top_n: 10, window: null,
    offset: 0, table_scroll: 0, chart: 'table', viewer_repeat: 1, viewer_box: true, viewer_frame: null,
    viewer_metric: 'energy', resource_task: '', resource_period: null,
    log_search: '', log_level: '', log_date: '', log_kind: 'events', log_part: 0, file: null,
  }
}

export const position = reactive<Position>(defaults())
export const candidateId = ref('')
export const positionReady = ref('')
export const positionNotice = ref('')
export const positionFailed = ref(false)
export const waitingForCandidate = computed(() => !!position.selection && !candidateId.value)
let revision = 0
let generation = 0
let saving = Promise.resolve()

/** Coalesce mutations within one Vue update and serialize writes across fast switches. */
function save() {
  const id = positionReady.value
  if (!id) return
  const data = JSON.stringify(position)
  const latest = ++revision
  saving = saving.then(async () => {
    if (latest !== revision && id === positionReady.value) return
    try { await api(`/experiments/${id}/view`, JSON.parse(data)) }
    catch {
      if (id === positionReady.value) ElMessage.warning(t('未能保存浏览位置。','Could not save this viewing position.'))
    }
  })
}
watch(position, save, { flush: 'sync' })

export function closePosition() {
  generation++
  positionFailed.value = false
  positionReady.value = ''
  positionNotice.value = candidateId.value = ''
}

export function chooseCandidate(row?: Candidate) {
  const old = position.selection
  candidateId.value = row?.id ?? ''
  if (!row) {
    position.selection = null
    position.viewer_frame = null
    return
  }
  position.task = row.task
  position.composition = row.composition
  if (old?.task !== row.task || old.attempt !== row.attempt || old.checksum !== row.checksum) {
    position.viewer_frame = null
    position.selection = { task: row.task, attempt: row.attempt, checksum: row.checksum }
  }
}

export function selectGroup(task: string, composition = '') {
  if (position.task === task && position.composition === composition) return
  if (task !== position.task) position.log_part = 0
  chooseCandidate()
  position.task = task
  position.composition = composition
  position.offset = position.table_scroll = 0
}

export const activeTask = computed({
  get: () => position.task,
  set(task: string) {
    if (task !== position.task) {
      position.search = ''
      position.group_page = 0
      selectGroup(task)
    }
  },
})

/** Resolve persisted identities locally even when the computing connection is unavailable. */
export async function openPosition(run: Experiment, tab?: DetailTab, explicitCandidate?: string) {
  closePosition()
  const request = generation
  try {
    await loadPosition(request, run, tab, explicitCandidate)
  } catch (error) {
    if (request !== generation) return
    positionFailed.value = true
    throw error
  }
}

async function loadPosition(request: number, run: Experiment, tab?: DetailTab, explicitCandidate?: string) {
  await saving
  if (request !== generation) return
  const id = run.id
  const saved = await api<Saved>(`/experiments/${id}/view`)
  if (request !== generation) return
  const state = { ...defaults(run), ...saved.view }
  let candidate = saved.candidate_id ?? ''
  if (explicitCandidate) {
    const row = await api<Candidate>(`/candidates/${explicitCandidate}`)
    if (request !== generation) return
    if (row.experiment !== id) throw new Error(t('候选来自其他实验。','The candidate belongs to another experiment.'))
    candidate = row.id
    if (candidate !== saved.candidate_id) state.viewer_frame = null
    state.task = row.task
    state.composition = row.composition
    state.selection = { task: row.task, attempt: row.attempt, checksum: row.checksum }
    state.offset = state.group_page = state.table_scroll = 0
    state.search = ''
  }
  if (tab) state.tab = tab
  if (state.selection && !candidate && !saved.incomplete) {
    const { groups } = await api<{ groups: Group[] }>(`/experiments/${id}/summary`)
    if (request !== generation) return
    state.selection = null
    state.viewer_frame = null
    const exists = groups.some(g => g.task === state.task && g.composition === state.composition)
    state.tab = exists ? 'analysis' : 'overview'
    state.offset = state.table_scroll = 0
    if (!exists) state.composition = ''
    positionNotice.value = exists
      ? t('原候选已不可用，已返回对应组成。','The saved candidate is unavailable. Showing its composition.')
      : t('原候选及组成已不可用，已返回概览。','The saved candidate and composition are unavailable. Showing the overview.')
  }
  Object.assign(position, state)
  candidateId.value = candidate
  positionReady.value = id
  if (tab || explicitCandidate || positionNotice.value) save()
}
