import type { SeedDraft } from '../components/seed'
import { shallowRef } from 'vue'
import type { Check, GenerationTask, Settings, Target } from '../api/types'
import { t } from '../locales'
import { draft, environment, go } from './workspace'

export const generatorNames: Record<string, string> = {
  airss: 'AIRSS', pyxtal: 'PyXtal', tcsp: 'TCSP', mattergen: 'MatterGen', crystalflow: 'CrystalFlow',
  symmetrix: 'Symmetrix', ase: 'ASE', torch_sim: 'torch_sim', slurm: 'Slurm', gpu: 'GPU', core: 'Core',
}
export function modeName(mode: string) {
  if (mode === 'formula') return t('固定组成', 'Fixed composition')
  if (mode === 'chemical_system') return t('元素集合', 'Chemical system')
  return t('无条件生成', 'Unconditional')
}
const labels: Record<string, [string, string]> = {
  profile: ['资源配置', 'Resource profile'], model: ['弛豫模型', 'Relaxation model'],
  mode: ['生成模式', 'Generation mode'], configuration: ['配置校验', 'Configuration'],
  checkpoint: ['模型权重', 'Model weights'], model_dir: ['模型目录', 'Model directory'],
  source_root: ['源码目录', 'Source directory'], source_commit: ['源码版本', 'Source revision'],
  adapter: ['外部适配器', 'External adapter'], environment_file: ['版本清单', 'Version manifest'],
  python: ['独立解释器', 'Independent Python'], workspace: ['工作区', 'Workspace'],
  template_dir: ['模板目录', 'Template directory'], tokenizer_dir: ['词表目录', 'Tokenizer directory'],
  seed_cell: ['种子文件', 'Seed file'], timeout: ['检查超时', 'Check timed out'],
  device: ['生成设备', 'Generation device'], visible_gpus: ['可见 GPU', 'Visible GPUs'], gres: ['GPU 申请量', 'GPU request'],
}
export function checkLabel(row: Check) {
  const label = labels[row.key]
  return label ? t(...label) : row.key
}
export function stateText(check: Check) {
  if (check.state === 'ready') return t('通过', 'Ready')
  if (check.state === 'unknown') return t('待验证', 'Unverified')
  if (check.state === 'unregistered') return t('未登记', 'Not registered')
  return check.required ? t('缺失或不兼容', 'Missing or incompatible') : t('需要配置', 'Setup needed')
}
export function blocked(row: Check) {
  return row.required && (row.state === 'missing' || row.state === 'unregistered')
}
export type TaskRow = { id: string; text: string }
export function editTasks(rows: GenerationTask[]): TaskRow[] {
  return rows.map(r => ({ id: r.task_id, text: r.conditions.formula ?? r.conditions.elements?.join(' ') ?? '' }))
}
export function taskRows(rows: TaskRow[], mode: string): GenerationTask[] {
  return rows.map(r => ({
    task_id: r.id.trim(), generation_mode: mode,
    conditions: mode === 'formula' ? { formula: r.text.trim() } : mode === 'chemical_system' ? { elements: r.text.split(/[\s,，;；]+/).filter(Boolean) } : {}
  }))
}

export type SavedForm = {
  flowVersion?: number
  seedDraft?: SeedDraft
  step: number; uid: string; settings: Settings; target: Target; storage: string; formulas: string
  cpuBudget?: number; params?: Settings['relaxation']; scheduler?: Settings['slurm']; seed?: string; tasks?: TaskRow[]; taskInput?: boolean
}
export const returnToSetup = shallowRef<{ environment: string; target: Target }>()
export const openedForm = shallowRef<{ form: SavedForm; trial: boolean; environment: string }>()
export function openForm(form: SavedForm, trial = false) {
  openedForm.value = { environment: environment.value, form: JSON.parse(JSON.stringify(form)), trial }
  draft.value = undefined
  returnToSetup.value = undefined
  go('new')
}
