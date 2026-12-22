/** Transient form selections are isolated from saved defaults, from other hosts and from each other. */
import { computed, reactive, watch } from 'vue'
import type { Bootstrap, Capabilities, Environment, SlurmOptions, SlurmResources } from '../api/types'
import { api } from '../api'
import { t } from '../locales'
import { allocationProblem, blankOptions, chooseSlurm, gpuLabel, gpuRequest, gpuTotal, needsManual, nonempty, savedDefaults, type Workload } from '../components/slurm'

type Discovery = {
  info?: SlurmResources; loading: boolean; failed: boolean; supported: boolean; checked: number
}
const snapshots = new WeakMap<Capabilities, Discovery>()
const unavailable: Discovery = { loading: false, failed: false, supported: false, checked: 0 }

function snapshot(caps?: Capabilities) {
  if (!caps?.features?.includes('slurm_resources')) return unavailable
  let state = snapshots.get(caps)
  if (!state) {
    state = reactive({ loading: false, failed: false, supported: true, checked: 0 })
    snapshots.set(caps, state)
  }
  return state
}

export async function loadSlurm(id: string, caps?: Capabilities, refresh = false) {
  const state = snapshot(caps)
  if (!state.supported || state.loading || (!refresh && state.checked && Date.now() - state.checked < 300_000)) return
  state.loading = true
  try {
    state.info = await api<SlurmResources>('/environments/' + id + '/slurm-resources' + (refresh ? '?refresh=true' : ''))
    state.checked = Date.now()
    state.failed = false
  } catch {
    state.failed = true
    state.checked = 0
    state.info = undefined
  } finally { state.loading = false }
}

export async function syncSlurmPreferences(profile?: Environment) {
  if (!profile || profile.kind === 'demo') return
  const data = await api<Bootstrap>('/environments')
  const saved = data.environments.find(row => row.id === profile.id)
  if (saved) profile.recent_slurm = saved.recent_slurm
}

type Key = Workload | 'automatic'
export type SlurmForm = ReturnType<typeof useSlurm>

export function useSlurm(
  profile: Environment, capabilities: () => Capabilities | undefined, enabled: () => boolean, needsGpu: () => boolean,
  automatic: () => boolean = () => false, initial?: SlurmOptions,
) {
  const discovery = computed(() => snapshot(capabilities()))
  // A successful check updates the next form. Keep the open form and its verification stable.
  const saved = { ...profile }
  const mode = computed<Workload>(() => needsGpu() ? 'gpu' : 'cpu')
  const key = computed<Key>(() => automatic() && needsGpu() ? 'automatic' : mode.value)
  const edits = reactive<Partial<Record<Key, SlurmOptions>>>({})
  const custom = reactive<Partial<Record<Key, boolean>>>({})
  if (initial) edits[key.value] = {
    ...blankOptions, ...(needsGpu() && !automatic() ? { gres: 'gpu:1' } : {}), ...initial,
  }

  function load(refresh = false) {
    if (enabled()) void loadSlurm(profile.id, capabilities(), refresh)
  }
  watch([enabled, capabilities], () => load(), { immediate: true })

  const fields = computed(() => {
    const current = edits[key.value]
    const options = current ?? chooseSlurm(saved, mode.value, discovery.value.info)
    if (automatic() && !needsGpu()) return { ...options, gres: '' }
    if (current || key.value !== 'automatic') return options
    const previous = edits.gpu ?? options
    const type = gpuRequest(String(previous.gres))?.type
    return { ...previous, gres: type ? 'gpu:' + type + ':1' : '' }
  })
  function change(update: SlurmOptions) {
    if (manual.value && discovery.value.info?.partitions.length) custom[key.value] = true
    const previous = edits[key.value] ?? fields.value
    edits[key.value] = { ...previous, ...update }
  }
  const customOnly = computed(() => needsManual(fields.value, needsGpu()))
  const manual = computed(() => !discovery.value.info?.partitions.length || customOnly.value || !!custom[key.value])
  function toggle() {
    if (manual.value && needsGpu() && !automatic() && !fields.value.gres) change({ gres:'gpu:1' })
    custom[key.value] = !manual.value
  }
  const issue = computed(() => {
    if (!enabled()) return ''
    if (discovery.value.loading) return t('正在读取 Slurm 资源…', 'Reading Slurm resources…')
    return allocationProblem(fields.value, needsGpu(), automatic(), discovery.value.info, manual.value, t)
  })
  const otherIssue = computed(() => {
    if (!enabled()) return ''
    const other = mode.value === 'gpu' ? 'cpu' : 'gpu'
    const data = edits[other]
    if (!data) return ''
    const manual = !discovery.value.info?.partitions.length || needsManual(data, other === 'gpu') || !!custom[other]
    const problem = allocationProblem(data, other === 'gpu', false, discovery.value.info, manual, t)
    return problem ? other.toUpperCase() + t(' 任务 · ', ' tasks · ') + problem : ''
  })
  function forSave(device: Workload) {
    if (!enabled()) return nonempty(savedDefaults(profile, device))
    const data = device === mode.value ? fields.value : edits[device] ?? savedDefaults(profile, device)
    return nonempty(data)
  }
  const source = computed(() => {
    if (edits[key.value]) return ''
    if (saved.recent_slurm?.[mode.value]) return t('上次成功使用', 'Last successful choice')
    if (Object.keys(savedDefaults(saved, mode.value)).length) return t('已保存的默认配置', 'Saved defaults')
    return discovery.value.info ? t('按服务器信息推荐', 'Suggested for this server') : ''
  })
  return reactive({ discovery, mode, fields, manual, customOnly, toggle, change, load, issue, otherIssue, forSave, source,
    gpu: computed(needsGpu), automatic: computed(automatic) })
}

export function probeMessage(options: SlurmOptions) {
  const count = gpuTotal(String(options.gres || ''))
  return t(
    '将申请 1 个 CPU' + (count ? '、' + count + ' 张 GPU' : '') + '，运行最长 1 分钟。检查' +
      (count ? '显卡、' : '') + '运行库和文件访问，不加载模型。',
    'Request 1 CPU' + (count ? ' and ' + count + (count === 1 ? ' GPU' : ' GPUs') : '') +
      ' for up to 1 minute. Check ' + (count ? 'GPUs, ' : '') + 'libraries and file access without loading a model.',
  )
}

export function probeWarning(options: SlurmOptions, visible: number | null) {
  const count = gpuTotal(String(options.gres || ''))
  if (!count || (visible ?? 0) >= count) return ''
  return t('本次检查没有确认所申请的全部显卡。请核对分区、GPU 数量和驱动后重试。',
    'Could not confirm all requested GPUs. Check the partition, GPU count and driver, then retry.')
}

export function describeGres(value: string) {
  const request = gpuRequest(value)
  if (!request) return value
  const model = request.type ? gpuLabel(request.type) : t('不限型号', 'Any model')
  return model + ' · ' + request.count + t(' 张', request.count === 1 ? ' GPU' : ' GPUs')
}

export function confirmProbe(options: SlurmOptions) {
  const site = t('集群默认', 'Cluster default')
  const selection = [probeMessage(options), t('计算分区  ', 'Partition  ') + (options.partition || site),
    t('计算账户  ', 'Account  ') + (options.account || site)]
  const gres = String(options.gres || '')
  if (gres) selection.push(gpuRequest(gres) ? 'GPU  ' + describeGres(gres) + ' (' + gres + ')' : 'GRES  ' + gres)
  return confirm(selection.join('\n'))
}
