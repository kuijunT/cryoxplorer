/** Slurm choices are display data. Only the original resource flags cross the job boundary. */
import type { Environment, SlurmOptions, SlurmPartition, SlurmResources } from '../api/types'

export type Workload = 'cpu' | 'gpu'
export const blankOptions: SlurmOptions = {
  partition: '', account: '', gres: '', cpus_per_task: '', memory: '', time_limit: '',
}

export function nonempty(options: SlurmOptions) {
  return Object.fromEntries(Object.entries(options).filter(([, v]) => v != null && v !== ''))
}

export function probeFlags(options: SlurmOptions) {
  const { partition, account, gres } = options
  return nonempty({ partition, account, gres })
}

export function gpuRequest(gres: string) {
  const match = /^gpu:(?:([a-zA-Z0-9_.-]+):)?([1-9]\d*)$/.exec(gres)
  return match ? { type: match[1] || '', count: Number(match[2]) } : undefined
}

export function gpuLabel(type: string) {
  return type.toUpperCase().replace(/NVLINK$/, 'NVLink')
}

export function gpuTotal(gres: string) {
  return gres.split(',').reduce((total, item) => total + (gpuRequest(item)?.count ?? 0), 0)
}

/** A list of models cannot represent an extra licence, multiple GRES or a partition list. */
export function needsManual(options: SlurmOptions, gpu: boolean) {
  const value = String(options.gres || '')
  return !!value && (!gpu || !gpuRequest(value)) || String(options.partition).includes(',')
}

export function gpuFlag(type: string, count: number) {
  return ['gpu', type, String(count)].filter(Boolean).join(':')
}

export function allowedAccounts(info?: SlurmResources, partition?: SlurmPartition) {
  return partition?.accounts ?? info?.accounts ?? []
}

export function recommendedPartition(info: SlurmResources, gpu: boolean) {
  const usable = info.partitions.filter(p => p.state === 'up' && p.accounts?.length !== 0)
  if (!gpu) return usable.find(p => p.name === info.default_partition)
  const candidates = usable.filter(p => p.gpu_nodes)
  if (candidates.length < 2) return candidates[0]
  const dedicated = candidates.filter(p => p.gpu_nodes === p.nodes)
  if (dedicated.length === 1) return dedicated[0]
  const named = dedicated.filter(p => p.name.toLowerCase() === 'gpu')
  return named.length === 1 ? named[0] : undefined
}

export function defaultAccount(info?: SlurmResources, partition?: SlurmPartition) {
  const names = allowedAccounts(info, partition)
  if (info?.default_account && names.includes(info.default_account)) return info.default_account
  return names.length === 1 ? names[0] : ''
}

export function savedDefaults(profile: Environment, mode: Workload): SlurmOptions {
  const defaults = profile.defaults
  if (!defaults) return {}
  if (defaults.gpu_slurm != null) return mode === 'gpu' ? defaults.gpu_slurm : defaults.slurm
  // Legacy releases shared one set of defaults. Never apply a previous GPU reservation to CPU work.
  const { partition, account, gres, ...limits } = defaults.slurm
  const legacyGPU = String(gres || '').split(',').some(flag => flag.split(':')[0] === 'gpu')
  if (legacyGPU === (mode === 'gpu')) return defaults.slurm
  return limits
}

export function chooseSlurm(profile: Environment, mode: Workload, info?: SlurmResources): SlurmOptions {
  const gpu = mode === 'gpu'
  const saved = savedDefaults(profile, mode)
  const recent = profile.recent_slurm?.[mode]
  const defaults = recent ? { ...saved, partition: '', account: '', gres: '', ...recent } : saved
  const partition = defaults.partition
    ? info?.partitions.find(p => p.name === defaults.partition)
    : info && recommendedPartition(info, gpu)
  return {
    ...blankOptions, ...defaults,
    partition: defaults.partition || partition?.name || '',
    account: defaults.account || defaultAccount(info, partition),
    gres: defaults.gres || (gpu ? 'gpu:1' : ''),
  }
}

export function allocationProblem(
  options: SlurmOptions, gpu: boolean, automatic: boolean, info: SlurmResources | undefined,
  manual: boolean, t: (zh: string, en: string) => string,
) {
  const gres = String(options.gres || '')
  if (!gpu && gres.split(',').some(flag => flag.split(':')[0] === 'gpu'))
    return t('当前任务只使用 CPU，请移除 GPU 申请。', 'Remove the GPU request for this CPU-only task.')
  if (gpu && automatic && (!gpuRequest(gres)?.type || gpuRequest(gres)?.count !== 1))
    return t('自动计算需要指定显卡型号，每个作业使用 1 张。', 'Select one specific GPU model per automatic job.')
  if (gpu && (!gpuTotal(gres) || gres.split(',').some(flag => flag.split(':')[0] === 'gpu' && !gpuRequest(flag))))
    return t('请选择 GPU 型号和数量，或检查手动填写的 GPU 申请。', 'Select a GPU model and count or check the manual GPU request.')
  if (manual || !info?.partitions.length) return ''
  const selected = info.partitions.find(p => p.name === (options.partition || info.default_partition))
  if (gpu && info.partitions.every(p => p.gpu_nodes === 0))
    return t('列出的分区均未提供 GPU。请刷新资源或向管理员确认其他分区。', 'No listed partition has GPUs. Refresh or ask about other partitions.')
  if (!options.partition && gpu)
    return t('请选择用于本次任务的 GPU 分区。', 'Select a GPU partition for this task.')
  if (options.partition && !selected)
    return t('当前列表中找不到已选分区。请重新选择或使用手动填写。', 'The selected partition is not listed. Choose again or use manual entry.')
  if (selected && !['up', 'unknown'].includes(selected.state))
    return t('该分区当前未启用，请选择其他分区。', 'This partition is unavailable. Select another one.')
  if (selected?.accounts?.length === 0)
    return t('未找到该分区可用的账户，请切换分区或核对权限。', 'No matching account. Check access or change partition.')
  const accounts = allowedAccounts(info, selected)
  if (accounts.length && options.account && !accounts.includes(String(options.account)))
    return t('当前账户不在该分区的账户列表中，请重新选择。', 'Select a listed account for this partition.')
  if (gpu && selected) {
    const request = gpuRequest(gres)
    if (selected.gpu_nodes === 0)
      return t('此分区未提供 GPU，请选择其他分区。', 'Choose a partition with GPUs.')
    if (request && selected.max_gpus != null) {
      const limit = request.type ? selected.gpus[request.type] : selected.max_gpus
      if (!limit || request.count > limit)
        return t('所选型号或数量与分区不匹配，请重新选择。', 'Check the GPU model and count for this partition.')
    }
  }
  return ''
}
