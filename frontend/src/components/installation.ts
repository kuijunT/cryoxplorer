import release from '../../package.json' with { type: 'json' }

/** Linux directories shared by the command builder and the generator setup dialog. */
export const installationDefaults = {
  sources: '~/packages', weights: '~/models',
  mattergen: '~/cryox-envs/mattergen', crystalflow: '~/cryox-envs/crystalflow',
}
export type InstallationPaths = typeof installationDefaults & {
  mattergen_models?: string[]; model_roots?: Record<string, string>; projects?: Record<string, string>
}
export type InstallPurpose = 'install' | 'weights' | 'adapter' | 'inventory' | 'source'
export type InstallContext = {
  purpose: InstallPurpose; paths: Record<string, string>; models?: string[]; modelDirs?: Record<string, string>
}
export type InstallStep = { phase: string; feature: string; command: string; marker: string }

export const packageDefaults = {
  core: '~/cryox-envs/workbench', package: `~/cryox/cryoxplorer-${release.version}-py3-none-any.whl`,
  wheelhouse: '~/cryox/wheels', adapter: `~/cryox/cryoxplorer_generators-${release.version}-py3-none-any.whl`,
}

// Mirror TCSP_PATHS on the computing host. These are examples, never submitted defaults.
export const tcspFiles = {
  database: 'data/data.csv', template_dir: 'data/mixed_data4', embeddings: 'data/matscholar-embedding.json',
  model_dir: 'BERTOS/trained_models/ICSD_CN', tokenizer_dir: 'BERTOS/tokenizer',
}
// Installation must work before an agent or a model catalog is available.
export const officialModels: Record<string, Record<string, string[]>> = {
  mattergen: {
    chemical_system: ['chemical_system'], unconditional: ['mattergen_base', 'mp_20_base'],
    property: ['dft_band_gap', 'space_group', 'dft_mag_density', 'ml_bulk_modulus',
      'chemical_system_energy_above_hull', 'dft_mag_density_hhi_score'],
  },
  crystalflow: {
    formula: ['CSP-mp-20'], unconditional: ['DNG-mp-20'], property: ['CSP-mp-calypso-60', 'DNG-mp-20-Ef'],
  },
}

export function installedModels(dirs: InstallationPaths, kind: string, mode: string) {
  const names = officialModels[kind]?.[mode] ?? []
  return kind === 'mattergen' && dirs.mattergen_models
    ? names.filter(name => dirs.mattergen_models?.includes(name)) : names
}

function child(root: string, name: string) {
  return root.replace(/\/+$/, '') + '/' + name
}

export function modelRoot(sources: string, kind: string) {
  return projectModels(child(sources, kind), kind)
}

export function projectModels(project: string, kind: string) {
  return child(project, kind === 'mattergen' ? 'checkpoints' : 'ckpt-v1.0.0')
}

export function profileName(label: string, names: string[]) {
  const taken = new Set(names.map(name => name.toLowerCase()))
  let n = 1
  while (taken.has((label + '-' + String(n).padStart(2, '0')).toLowerCase())) n++
  return label + '-' + String(n).padStart(2, '0')
}

export function uniqueEnvironment(kind: string, interpreters: string[], saved: string[]) {
  const known = [...new Set(saved.filter(Boolean))]
  if (known.length) return known.length === 1 ? known[0] : ''
  const matching = [...new Set(interpreters.filter(path => path.replace(/\/+$/, '').split('/').pop()?.toLowerCase().replace(/^\./, '') === kind))]
  return matching.length === 1 ? matching[0] : ''
}

export function generatorPaths(dirs: InstallationPaths, kind: string, mode: string, model?: string): Record<string, string> {
  if (kind === 'tcsp') return { resource_root: child(dirs.sources, 'TCSP') }
  if (kind !== 'mattergen' && kind !== 'crystalflow') return {}
  const environment = dirs[kind]
  const source_root = dirs.projects?.[kind] || child(dirs.sources, kind)
  const environment_file = child(environment, 'inventory.json')
  const root = dirs.model_roots?.[kind] || projectModels(source_root, kind)
  if (mode === 'shared') return { environment, source_root, model_root: root, environment_file }
  const id = model ?? installedModels(dirs, kind, mode)[0] ?? officialModels[kind][mode]?.[0]
  if (!id || !officialModels[kind][mode]?.includes(id)) throw new Error('Incompatible model and generation mode')
  const weights = kind === 'mattergen' ? id : 'ckpt-v1.0.0/' + id
  const model_dir = dirs.model_roots ? child(root, id) : child(dirs.weights, weights)
  return { environment, source_root, model_dir, environment_file }
}

/** Derive hints without changing the paths supplied by the user or the installation wizard. */
export function pathExamples(dirs: InstallationPaths, kind: string, mode: string, entered: Record<string, string>, model?: string): Record<string, string> {
  if (kind === 'model') return { model: '~/models/MACE.model' }
  // Only home-relative examples belong in help text. Never echo a real absolute host path.
  const examples = { ...installationDefaults }
  for (const key of Object.keys(examples) as (keyof typeof installationDefaults)[]) {
    if (dirs[key]?.startsWith('~/')) examples[key] = dirs[key]
  }
  const roots = dirs.model_roots && Object.fromEntries(Object.entries(dirs.model_roots).filter(([, path]) => path.startsWith('~/')))
  const samples = generatorPaths({ ...examples, mattergen_models: dirs.mattergen_models, model_roots: roots }, kind, mode, model)
  if (mode === 'shared' && !roots?.[kind] && entered.source_root?.startsWith('~/')) samples.model_root = projectModels(entered.source_root, kind)
  if (kind === 'tcsp') {
    const root = entered.resource_root?.startsWith('~/') ? entered.resource_root : samples.resource_root
    for (const [key, file] of Object.entries(tcspFiles)) samples[key] = child(root, file)
  } else if (entered.environment?.startsWith('~/')) samples.environment_file = child(entered.environment, 'inventory.json')
  return samples
}
