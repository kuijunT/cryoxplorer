/** Stable generator/mode pairs for form selection, templates and historical runs. */
import type { Experiment, Generation, GeneratorInfo, ParameterRule, Settings } from '../api/types'

export type Title = [string, string]
export const categories: Record<string, Title> = {
  random: ['随机搜索', 'Random search'],
  prototype: ['模板替换', 'Template substitution'],
  conditioned: ['条件生成', 'Conditional generation'],
  free: ['无条件生成', 'Unconditional generation'],
}

export type Method = {
  group: string
  name: string
  mode: string
  title: Title
  description: Title
  input: 'formula' | 'cell' | 'elements' | 'none' | 'property'
  resource: 'optional' | 'database' | 'model'
  pins: string[]
}

export const methods: Method[] = [
  {
    group: 'random', name: 'airss', mode: 'formula', title: ['通用随机搜索', 'General random search'],
    description: ['按组成、原子间距和对称性等条件随机构造晶体。', 'Build random crystals with composition, separation and symmetry constraints.'],
    input: 'formula', resource: 'optional', pins: ['NFORM', 'SYMMOPS', 'MINSEP', 'VARVOL'],
  },
  {
    group: 'random', name: 'pyxtal', mode: 'formula', title: ['按对称位点生成', 'Symmetry site generation'],
    description: ['按 Wyckoff 位点构造，仅保留初始空间群与目标一致的结构。', 'Place atoms on Wyckoff sites and check the space group before relaxation.'],
    input: 'formula', resource: 'optional', pins: ['formula_units'],
  },
  {
    group: 'prototype', name: 'tcsp', mode: 'formula', title: ['原型替换', 'Prototype substitution'],
    description: ['从数据库中检索相似晶体原型，替换元素形成候选结构。', 'Find similar crystal prototypes in a database and substitute elements.'],
    input: 'formula', resource: 'database', pins: ['topn'],
  },
  {
    group: 'conditioned', name: 'mattergen', mode: 'chemical_system', title: ['限定元素集合', 'Fixed element set'],
    description: ['限定元素种类，允许多种配比。例如 Li O。', 'Specify the elements and allow different ratios, for example Li O.'],
    input: 'elements', resource: 'model', pins: ['diffusion_guidance_factor'],
  },
  {
    group: 'conditioned', name: 'mattergen', mode: 'property', title: ['按材料性质生成 · MatterGen', 'Property targets · MatterGen'],
    description: ['按目标性质引导扩散采样。目标值尚未实测。', 'Guide diffusion toward a target. Property values have not been evaluated.'],
    input: 'property', resource: 'model', pins: ['diffusion_guidance_factor'],
  },
  {
    group: 'conditioned', name: 'crystalflow', mode: 'formula', title: ['固定晶胞组成', 'Fixed cell composition'],
    description: ['填写完整晶胞计量。Na4Cl4 表示各 4 个原子，不会约简。', 'Use full cell counts. Na4Cl4 requires four atoms of each element.'],
    input: 'cell', resource: 'model', pins: ['ode_steps'],
  },
  {
    group: 'conditioned', name: 'crystalflow', mode: 'property', title: ['按材料性质生成 · CrystalFlow', 'Property targets · CrystalFlow'],
    description: ['指定组成与生成压力，或按目标形成能引导采样。目标值尚未实测。', 'Specify cell counts and pressure or guide sampling by formation energy. Target values have not been evaluated.'],
    input: 'property', resource: 'model', pins: ['ode_steps', 'guide_factor'],
  },
  {
    group: 'free', name: 'mattergen', mode: 'unconditional', title: ['扩散生成', 'Diffusion sampling'],
    description: ['扩散模型从噪声中逐步生成晶体，组成由模型决定。', 'Sample crystals from noise using diffusion. The model chooses the composition.'],
    input: 'none', resource: 'model', pins: [],
  },
  {
    group: 'free', name: 'crystalflow', mode: 'unconditional', title: ['流模型生成', 'Flow sampling'],
    description: ['由流模型同时生成元素种类、原子坐标和晶格。', 'Generate species, coordinates and lattices using a flow model.'],
    input: 'none', resource: 'model', pins: ['ode_steps'],
  },
]

export const keyOf = (item: Pick<Method, 'name' | 'mode'>) => item.name + '.' + item.mode
export const methodByKey = (key: string) => methods.find(item => keyOf(item) === key)
export function methodTitle(key: string): Title {
  if (key === 'stage') return ['再弛豫', 'Refinement']
  if (key === 'replay') return ['重放已有候选', 'Replay existing candidates']
  return methodByKey(key)?.title ?? ['待确认方法', 'Unresolved method']
}

export function methodKey(name?: string, mode?: string) {
  const matching = methods.filter(m => m.name === name && (!mode || mode === m.mode))
  return matching.length === 1 ? keyOf(matching[0]) : 'unknown'
}

type ProfileRef = { name: string; generator: string; mode?: string; aliases?: string[] }
export function templateMethod(settings: Settings, profiles: ProfileRef[] = []) {
  if (settings.stage) return 'stage'
  if (settings.replay) return 'replay'
  const profile = profiles.find(p => p.name === settings.profile || (settings.profile && p.aliases?.includes(settings.profile)))
  if (settings.generation) {
    const { name, mode, tasks } = settings.generation
    const modes = new Set(tasks?.map(row => row.generation_mode))
    if (modes.size > 1 || (mode && modes.size && !modes.has(mode))) return 'unknown'
    return methodKey(name, mode || tasks?.[0]?.generation_mode)
  }
  if (settings.seed !== undefined) return profile && profile.generator !== 'airss' ? 'unknown' : 'airss.formula'
  if (profile) return methodKey(profile.generator, profile.mode)
  return 'unknown'
}

export function runMethod(row: Experiment) {
  if (row.settings?.stage) return 'stage'
  if (row.mode === 'replay' || row.settings?.replay) return 'replay'
  return methodKey(row.generator, row.generation_mode ?? row.state?.generation_mode ?? row.settings?.generation?.mode)
}

// Old agents expose only examples. Keep their supported keys and validation bounds.
export function controls(info: GeneratorInfo | undefined, mode: string, model?: string): Record<string, ParameterRule> {
  const fields = (model && info?.models?.[model]?.fields) || info?.fields?.[mode]
  if (fields) return fields
  const rules: Record<string, ParameterRule> = {}
  for (const [key, value] of Object.entries(info?.parameters ?? {})) {
    if (typeof value !== 'number' && typeof value !== 'boolean') continue
    if (key === 'diffusion_guidance_factor' && mode === 'unconditional') continue
    if (typeof value === 'boolean') rules[key] = { type: 'boolean', default: value }
    else if (key === 'diffusion_guidance_factor') rules[key] = { type: 'number', default: value, exclusiveMin: 0 }
    else rules[key] = { type: 'integer', default: value, min: key === 'seed' ? 0 : 1,
      max: key === 'seed' ? 4294967295 : key === 'space_group' ? 230 : undefined }
  }
  return rules
}

export function parameterDefaults(rules: Record<string, ParameterRule>): Generation['parameters'] {
  return Object.fromEntries(Object.entries(rules).flatMap(([k, v]) => v.default == null && !v.optional ? [] : [[k, v.default]]))
}

/** An inactive alternative can stay editable in memory but must never shadow the active one. */
export function effectiveParameters(parameters: Generation['parameters']) {
  const values = { ...parameters }
  if (values.step_lr != null) delete values.ode_steps
  if (values.lattice != null) delete values.factor
  return values
}

export function integrationSteps(step: number) {
  const inverse = 1 / step
  // Python round uses the even integer at ties.
  const low = Math.floor(inverse)
  return inverse - low === 0.5 && low % 2 === 0 ? low : Math.round(inverse)
}

/** Older symmetry-site inputs defaulted to one unit when the YAML omitted this field. */
export function restoredParameters(method: string, rules: Record<string, ParameterRule>, stored: Generation['parameters'],
  registered?: Generation['parameters']) {
  const defaults = parameterDefaults(rules)
  if (method === 'pyxtal.formula' && rules.formula_units) defaults.formula_units = 1
  return { ...defaults, ...registered, ...stored }
}

/** Stable order even when a JSON transport sorts keys alphabetically. */
export function orderedFields(method: string, keys: string[]) {
  const priorities: Record<string, string[]> = {
    'airss.formula': ['NFORM', 'SYMMOPS', 'MINSEP', 'VARVOL', 'PACKING', 'SLACK', 'AUTOSLACK',
      'CONS', 'ACONS', 'COMPACT', 'SYSTEM', 'SYMMNO', 'BREAKAMP'],
    'pyxtal.formula': ['space_group', 'formula_units', 'seed', 'max_count', 'factor', 't_factor', 'symprec', 'angle_tolerance'],
    'tcsp.formula': ['topn', 'target_space_group', 'allow_oxidation_fallback', 'save_metadata'],
    'mattergen.chemical_system': ['diffusion_guidance_factor', 'seed', 'sampling_batch_size', 'n_steps_corrector', 'position_snr', 'cell_snr'],
    'mattergen.unconditional': ['seed', 'sampling_batch_size', 'n_steps_corrector', 'position_snr', 'cell_snr'],
    'crystalflow.formula': ['ode_steps', 'seed', 'sampling_batch_size', 'anneal_coords', 'anneal_lattice', 'anneal_slope', 'anneal_offset'],
    'crystalflow.unconditional': ['ode_steps', 'seed', 'sampling_batch_size', 'anneal_coords', 'anneal_lattice', 'anneal_slope', 'anneal_offset'],
  }
  const order = priorities[method] ?? (method === 'mattergen.property'
    ? priorities['mattergen.chemical_system'] : ['guide_factor', 'ode_steps', 'step_lr', 'dataset', 'seed', 'sampling_batch_size'])
  const secondary = ['seed', 'sampling_batch_size', 'n_steps_corrector', 'position_snr', 'cell_snr',
    'position_max_step_size', 'cell_max_step_size', 'anneal_coords', 'anneal_lattice', 'anneal_slope',
    'anneal_offset', 'step_lr', 'dataset', 'anneal_type', 'record_trajectories',
    'hall_number', 'conventional', 'use_asu', 'lattice', 'sites', 'element_pairs']
  return [...new Set([...order, ...secondary, ...keys].filter(key => keys.includes(key)))]
}

export function restoreStep(form?: { step: number; flowVersion?: number }) {
  if (!form) return 0
  const step = form.flowVersion === 2 ? form.step : form.step > 1 ? form.step - 1 : form.step
  return Math.max(0, Math.min(2, step))
}

/** Preview flat, integer formulas only. The core remains authoritative for formula parsing. */
export function cellPreview(text: string, units: number) {
  if (!Number.isSafeInteger(units) || units < 1 || !/^([A-Z][a-z]?([1-9]\d*)?)+$/.test(text)) return
  const counts = new Map<string, number>()
  for (const [, element, amount] of text.matchAll(/([A-Z][a-z]?)(\d*)/g)) {
    counts.set(element, (counts.get(element) ?? 0) + Number(amount || 1) * units)
  }
  const total = [...counts.values()].reduce((a, b) => a + b, 0)
  if (!Number.isSafeInteger(total)) return
  return { formula: [...counts].map(([symbol, n]) => symbol + (n === 1 ? '' : n)).join(''), total }
}
