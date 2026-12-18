/** The same labels are used in the editor, change previews and read-only templates. */
import { t } from '../locales'
import type { Title } from './methods'

const fields: Record<string, [Title, Title, string?]> = {
  'raw-seed': [['种子原文', 'Seed source'], ['结构块和复杂指令保留原文。', 'Preserve structural blocks and complex directives.']],
  NFORM: [['化学式单元数', 'Formula units'], ['每个晶胞的单元数，支持范围。', 'Units per cell or a range.']],
  SYMMETRY: [['对称性', 'Symmetry'], ['对称操作数和空间群编号分别设置。', 'Choose operation counts or a group number.']],
  SYMMOPS: [['对称操作数', 'Symmetry operations'], ['操作数或范围。', 'Count or range of operations.']],
  SYMMNO: [['空间群编号', 'Space group'], ['请输入 1–230 的整数。', 'Enter an integer from 1 to 230.']],
  SYSTEM: [['晶系', 'Crystal system'], ['限制构造的晶系。', 'Constrain the crystal system.']],
  MINSEP: [['最小原子间距', 'Minimum separation'], ['各元素对的默认间距。', 'Default separation for all element pairs.'], 'Å'],
  element_pairs: [['元素对最小间距', 'Pair separations'], ['为特定元素对设置单独的最小间距。', 'Override the minimum distance for selected element pairs.'], 'Å'],
  VARVOL: [['参考体积', 'Reference volume'], ['用于可变体积搜索，按种子组成设置。', 'Reference for variable-volume generation.'], 'Å³'],
  COMPACT: [['紧凑晶胞', 'Compact cells'], ['对构造的晶胞进行约化。', 'Reduce the generated cell.']],
  SLACK: [['自动间距调节', 'Separation slack'], ['自动估计最小间距时使用。', 'Adjustment for automatic separation estimates.']],
  space_group: [['空间群编号', 'Space group'], ['1–230，必须与晶胞组成相容。', '1–230, compatible with the cell composition.']],
  formula_units: [['化学式单元数', 'Formula units'], ['NaCl × 4 生成 Na₄Cl₄。', 'NaCl × 4 gives Na₄Cl₄.']],
  factor: [['初始体积系数', 'Initial volume factor'], ['缩放随机晶胞的初始体积估计。', 'Scale the initial cell volume estimate.']],
  t_factor: [['原子间距系数', 'Separation factor'], ['缩放构造时的距离容差矩阵。', 'Scale the interatomic distance matrix.']],
  symprec: [['空间群识别距离容差', 'Symmetry distance tolerance'], ['复核初始结构空间群的距离容差。', 'Distance tolerance for checking the initial space group.'], 'Å'],
  angle_tolerance: [['空间群识别角度容差', 'Symmetry angle tolerance'], ['复核初始结构空间群的角度容差。', 'Angle tolerance for checking the initial space group.'], '°'],
  seed: [['随机种子', 'Random seed'], ['固定软件和硬件环境后可用于重复采样。', 'Repeat sampling in a fixed software and hardware environment.']],
  max_count: [['最大构造次数', 'Construction limit'], ['每个候选的内部构造次数上限。', 'Maximum construction attempts per sample.']],
  topn: [['原型化学式数量', 'Prototype formulas'], ['先选原型化学式，再截取候选结构。', 'Select prototype formulas before limiting candidates.']],
  save_metadata: [['保存生成元数据', 'Save generation metadata'], ['记录原型来源和替换信息。', 'Record provenance and substitutions.']],
  allow_oxidation_fallback: [['无氧化态匹配时放宽筛选', 'Relax oxidation filter if unmatched'], ['关闭后没有匹配的原型将终止该任务。', 'When off, fail the task if no compatible prototype exists.']],
  target_space_group: [['目标空间群', 'Target space group'], ['留空保留所有空间群，在截取候选前筛选。', 'Leave blank for all groups. Applied before limiting candidates.']],
  sampling_batch_size: [['采样批大小', 'Sampling batch size'], ['每次采样的样本数，受显存限制。', 'Samples per generation batch, limited by GPU memory.']],
  diffusion_guidance_factor: [['条件引导强度', 'Guidance strength'], ['限定元素集合的引导强度，必须大于零。', 'Positive strength of the element constraint.']],
  n_steps_corrector: [['每步校正次数', 'Corrector steps'], ['每个采样步的校正次数，0 表示关闭。', 'Corrections per sampling step. Zero disables corrections.']],
  position_snr: [['原子位置校正信噪比', 'Position corrector SNR'], ['控制坐标校正步长，必须大于零。', 'Positive signal-to-noise ratio for position updates.']],
  cell_snr: [['晶胞校正信噪比', 'Cell corrector SNR'], ['控制晶胞校正步长，必须大于零。', 'Positive signal-to-noise ratio for cell updates.']],
  ode_steps: [['积分步数', 'Integration steps'], ['每个样本的积分步数，步长为其倒数。', 'Integration steps per sample. Step size is the reciprocal.']],
  anneal_coords: [['坐标退火', 'Coordinate annealing'], ['在生成时调整原子坐标的更新幅度。', 'Adjust coordinate updates during generation.']],
  anneal_lattice: [['晶格退火', 'Lattice annealing'], ['在生成时调整晶格的更新幅度。', 'Adjust lattice updates during generation.']],
  anneal_slope: [['退火斜率', 'Annealing slope'], ['开启退火后生效，0 表示不放大。', 'Applies when annealing is enabled. Zero keeps updates unchanged.']],
  anneal_offset: [['退火起点', 'Annealing offset'], ['启用退火后开始调整的归一化时间，范围 0–1。', 'Normalized starting time from 0 to 1 when annealing is enabled.']],
}

export function parameterLabel(key: string) {
  const item = fields[key]
  return item ? t(...item[0]) + (item[2] ? ' (' + item[2] + ')' : '') : key
}
export function parameterHelp(key: string) {
  return fields[key] ? t(...fields[key][1]) : key
}
export function displayValue(value: unknown) {
  if (typeof value === 'boolean') return value ? t('开启','On') : t('关闭','Off')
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
