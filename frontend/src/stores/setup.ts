import type { SeedDraft } from '../components/seed'
import { shallowRef } from 'vue'
import type { Check, Settings, Target } from '../api/types'
import { methodByKey } from '../components/methods'
import { t } from '../locales'
import { draft, environment, go } from './workspace'

export const generatorNames: Record<string, string> = {
  airss: 'AIRSS', pyxtal: 'PyXtal', tcsp: 'TCSP', mattergen: 'MatterGen', crystalflow: 'CrystalFlow',
  symmetrix: 'Symmetrix', ase: 'ASE', torch_sim: 'torch_sim', slurm: 'Slurm', gpu: 'GPU', core: 'Core',
}
export const generatorModes: Record<string, string[]> = {
  tcsp: ['formula'], mattergen: ['chemical_system', 'unconditional', 'property'], crystalflow: ['formula', 'unconditional', 'property'],
}
export function modeName(generator: string, mode: string) {
  if (mode === 'shared') return t('共享配置', 'Shared configuration')
  const method = methodByKey(generator + '.' + mode)
  if (!method) return mode
  return t(...method.title) + (mode === 'unconditional' ? t('（无条件）', ' (unconditional)') : '')
}
const labels: Record<string, [string, string]> = {
  profile: ['生成器配置', 'Generator configuration'], model: ['弛豫模型', 'Relaxation model'],
  mode: ['生成模式', 'Generation mode'], configuration: ['配置校验', 'Configuration'],
  checkpoint: ['模型权重', 'Model weights'], model_dir: ['模型目录', 'Model directory'],
  source_root: ['源码目录', 'Source directory'], source_commit: ['源码版本', 'Source revision'],
  adapter: ['生成器连接组件', 'Generator connector'], environment_file: ['环境依赖清单', 'Environment inventory'],
  python: ['生成器 Python 环境', 'Generator Python environment'], workspace: ['工作区', 'Workspace'],
  template_dir: ['模板目录', 'Template directory'], tokenizer_dir: ['词表目录', 'Tokenizer directory'],
  seed_cell: ['种子文件', 'Seed file'], timeout: ['检查超时', 'Check timed out'],
  device: ['生成设备', 'Generation device'], visible_gpus: ['可见 GPU', 'Visible GPUs'], gres: ['GPU 型号与数量', 'GPU model and count'],
}
export function checkLabel(row: Check) {
  const label = labels[row.key]
  return label ? t(...label) : row.key
}
export function stateText(check: Check) {
  if (check.state === 'ready') return t('通过', 'Ready')
  if (check.state === 'unknown' && check.key === 'adapter') return t('尚未检查生成器连接', 'Generator connection not checked')
  if (check.state === 'unknown' && check.action === 'probe') return t('GPU 需要在计算节点验证', 'Verify GPU on a compute node')
  if (check.state === 'unknown' && check.action === 'diagnose') return t('需要检查软件与依赖', 'Check software and dependencies')
  if (check.state === 'unknown') return t('未能确认，请重新检查', 'Could not verify. Recheck.')
  if (check.state === 'unregistered') return t('未配置', 'Not configured')
  return check.required ? t('缺失或不兼容', 'Missing or incompatible') : t('需要配置', 'Setup needed')
}
export function blocked(row: Check) {
  return row.required && (row.state === 'missing' || row.state === 'unregistered')
}
export { editTasks, taskRows } from '../components/targets'
import type { TaskRow } from '../components/targets'
export type { TaskRow }

export type SavedForm = {
  flowVersion?: number
  seedDraft?: SeedDraft
  step: number; uid: string; settings: Settings; target: Target; storage: string; formulas: string
  cpuBudget?: number; params?: Settings['relaxation']; scheduler?: Settings['slurm']; seed?: string; tasks?: TaskRow[]; taskInput?: boolean
}
export const returnToSetup = shallowRef<{ environment: string; target: Target; modelId?: string; scheduler?: Settings['slurm'] }>()
export const openedForm = shallowRef<{ form: SavedForm; trial: boolean; environment: string }>()
export function openForm(form: SavedForm, trial = false) {
  openedForm.value = { environment: environment.value, form: JSON.parse(JSON.stringify(form)), trial }
  draft.value = undefined
  returnToSetup.value = undefined
  go('new')
}
