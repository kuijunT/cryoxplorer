/** Keep the saved configuration separate from the per-checkpoint execution key. */
import type { Profile } from '../api/types'

const titles: Record<string, [string, string]> = {
  mattergen_base: ['无条件生成 · Alex-MP-20', 'Unconditional · Alex-MP-20'],
  mp_20_base: ['无条件生成 · MP-20', 'Unconditional · MP-20'],
  chemical_system: ['限定元素集合', 'Element set'],
  space_group: ['指定空间群', 'Space group'],
  dft_band_gap: ['指定带隙', 'Band gap'],
  dft_mag_density: ['指定磁矩密度', 'Magnetic density'],
  ml_bulk_modulus: ['指定体积模量', 'Bulk modulus'],
  chemical_system_energy_above_hull: ['元素集合与凸包以上能量', 'Element set and energy above hull'],
  dft_mag_density_hhi_score: ['磁矩密度与 HHI 指数', 'Magnetic density and HHI score'],
  'CSP-mp-20': ['固定晶胞组成', 'Fixed cell composition'],
  'DNG-mp-20': ['无条件生成', 'Unconditional generation'],
  'CSP-mp-calypso-60': ['晶胞组成与压力', 'Cell composition and pressure'],
  'DNG-mp-20-Ef': ['每原子形成能', 'Formation energy per atom'],
}

export function modelTitle(id: string): [string, string] {
  return titles[id] ?? [id, id]
}

export function namedProfile(profiles: Profile[], name?: string) {
  return name ? profiles.find(p => p.name === name || p.aliases?.includes(name)) : undefined
}

export function preferredProfile(profiles: Profile[], family?: string) {
  const matches = profiles.filter(p => p.available)
  return (family && matches.find(p => p.shared_name === family)) || matches[0]
}

export function defaultModel(ids: string[], profiles: Profile[]) {
  const ready = ids.filter(id => profiles.some(p => p.available && p.model_id === id))
  const choices = ready.length ? ready : ids
  return ['mattergen_base', 'dft_band_gap', 'CSP-mp-calypso-60'].find(id => choices.includes(id)) ?? choices[0] ?? ''
}
