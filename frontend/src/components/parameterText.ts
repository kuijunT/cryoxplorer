/** Scientific parameter names stay identical in forms, previews and saved templates. */
import { t } from '../locales'
import type { Title } from './methods'

const help: Record<string, Title> = {
  NFORM: ['每个晶胞包含的化学式单元数', 'Formula units per cell'],
  SYMMOPS: ['生成结构时允许的对称操作数', 'Allowed symmetry operation counts'],
  MINSEP: ['每对元素允许的最短距离（Å）', 'Minimum pair distance (Å)'],
  VARVOL: ['按各体系的组成估算初始体积（Å³）', 'Initial volume by composition (Å³)'],
  PACKING: ['值越大，初始体积越小', 'Higher values give smaller cells'],
  SLACK: ['固定放宽最小间距', 'Fixed distance reduction'],
  AUTOSLACK: ['生成困难时逐步放宽间距', 'Ease spacing if generation fails'],
  CONS: ['限制晶胞边长的差异', 'Limit cell edge ratios'],
  ACONS: ['排除过扁的晶胞', 'Exclude flat cells'],
  COMPACT: ['约化晶胞，简化晶格表示', 'Reduce the cell basis'],
  SYSTEM: ['限定晶系', 'Crystal system'],
  SYMMNO: ['限定空间群编号或范围', 'Space group numbers or ranges'],
  BREAKAMP: ['破坏对称性的位移 (Å)', 'Symmetry breaking shift (Å)'],

  hall_number: ['选择空间群的 Hall 设置', 'Select a Hall setting for the space group'],
  conventional: ['输入化学式单元数对应的晶胞', 'Cell used for input counts'],
  use_asu: ['在不对称单元中采样', 'Sample in the asymmetric unit'],
  lattice: ['固定晶格长度和角度', 'Fix lattice lengths and angles'],
  sites: ['按元素指定 Wyckoff 位点', 'Set Wyckoff sites per element'],
  element_pairs: ['覆盖特定元素对的最小距离', 'Override pair distances'],
  space_group: ['目标空间群编号（1–230）', 'Target space group (1–230)'],
  formula_units: ['指定晶胞中的化学式单元数', 'Formula units in the selected cell'],
  seed: ['控制随机采样的起点', 'Random seed for sampling'],
  max_count: ['每个候选最多构造几次', 'Trials per candidate'],
  factor: ['缩放初始晶胞体积', 'Initial volume multiplier'],
  t_factor: ['缩放原子间距容差', 'Distance tolerance multiplier'],
  symprec: ['识别对称性的距离容差', 'Symmetry tolerance'],
  angle_tolerance: ['识别对称性的角度容差', 'Angle tolerance'],

  topn: ['先筛选多少个相似的原型化学式', 'Number of similar prototype formulas'],
  target_space_group: ['只保留匹配的空间群', 'Filter by space group'],
  allow_oxidation_fallback: ['无匹配时放宽氧化态限制', 'Relax oxidation filter if unmatched'],
  save_metadata: ['保存原型来源和替换信息', 'Save prototype and substitution data'],

  diffusion_guidance_factor: ['目标条件的引导强度', 'Strength of target guidance'],
  sampling_batch_size: ['每批同时生成的样本数', 'Samples per batch'],
  n_steps_corrector: ['每步校正次数，0 为关闭', 'Corrections per step, 0 to skip'],
  position_snr: ['原子位置校正信噪比', 'Position correction SNR'],
  cell_snr: ['晶胞校正信噪比', 'Cell correction SNR'],

  position_max_step_size: ['原子位置校正步长上限', 'Maximum position correction step'],
  cell_max_step_size: ['晶胞校正步长上限', 'Maximum cell correction step'],
  record_trajectories: ['保存生成轨迹，增加内存及磁盘用量', 'Save generation trajectories. Uses extra memory and disk.'],
  step_lr: ['积分步长，按倒数取整得到步数', 'Step size, steps equal its rounded reciprocal'],
  guide_factor: ['性质条件的引导强度', 'Property guidance strength'],
  dataset: ['原子数量分布', 'Atom count distribution'],
  anneal_type: ['对原子类型启用退火', 'Anneal atom types'],
  ode_steps: ['生成每个样本的积分步数', 'Integration steps per sample'],
  anneal_coords: ['对原子坐标启用退火', 'Anneal atomic coordinates'],
  anneal_lattice: ['对晶格启用退火', 'Anneal the lattice'],
  anneal_slope: ['退火强度的变化速率', 'Annealing rate'],
  anneal_offset: ['退火起点（0–1）', 'Annealing start time (0–1)'],
}

const targets: Record<string, Title> = {
  formula: ['完整晶胞化学式', 'Full cell formula'], elements: ['元素集合', 'Element set'],
  space_group: ['目标空间群', 'Space group'], dft_band_gap: ['目标带隙', 'Band gap'],
  dft_mag_density: ['目标磁矩密度', 'Magnetic density'], ml_bulk_modulus: ['目标体积模量', 'Bulk modulus'],
  energy_above_hull: ['凸包上方能量', 'Energy above hull'], hhi_score: ['资源供应 HHI 指标', 'Resource supply HHI'],
  pressure: ['生成压力', 'Generation pressure'], formation_energy_per_atom: ['目标形成能', 'Formation energy'],
}
export function targetLabel(key: string) {
  return targets[key] ? t(...targets[key]) : key
}
export function parameterLabel(key: string, method?: string) {
  if (key === 'raw-seed') return t('AIRSS 结构生成模板（.cell）', 'AIRSS structure generation template (.cell)')
  if (key === 'element_pairs' && method !== 'pyxtal.formula') return t('MINSEP 元素对', 'MINSEP element pairs')
  return key
}
export function parameterHelp(key: string) {
  return help[key] ? t(...help[key]) : key
}
export function displayValue(value: unknown) {
  if (typeof value === 'boolean') return value ? t('开启','On') : t('关闭','Off')
  if (value && typeof value === 'object') return JSON.stringify(value)
  return value == null || value === '' ? '—' : String(value)
}
export function quantityName(name: string, task = false) {
  if (name === 'airss') return t('每体系尝试上限', 'Maximum attempts per system')
  if (name === 'tcsp') return t('每任务候选截取上限', 'Candidate limit per task')
  return task ? t('每任务请求样本数', 'Requested samples per task') : t('每体系请求样本数', 'Requested samples per system')
}

export function quantityTotal(name: string, replay = false) {
  if (replay || name === 'tcsp') return t('候选上限', 'Candidate limit')
  if (name === 'airss') return t('最多尝试', 'Max attempts')
  return t('请求样本', 'Samples requested')
}
