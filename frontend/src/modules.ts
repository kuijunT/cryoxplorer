import type { Experiment, Panel } from './api/types'

export type DetailTab = 'overview' | 'analysis' | 'viewer' | 'usage' | 'logs' | 'files'
export type ModuleId = 'structure'

type Module = {
  id: ModuleId
  icon: string
  list: Panel
  templates: Panel
  environment: ModuleId
  tabs: readonly DetailTab[]
}

// Old registrations implicitly belong to structure search. Only installed modules are listed.
export const modules: readonly Module[] = [{
  id: 'structure', icon: 'viewer', list: 'structure', templates: 'templates', environment: 'structure',
  tabs: ['overview', 'analysis', 'viewer', 'usage', 'logs', 'files'],
}]

export function moduleOf(run?: Experiment) {
  return modules.find(item => item.id === (run?.module ?? 'structure'))
}
