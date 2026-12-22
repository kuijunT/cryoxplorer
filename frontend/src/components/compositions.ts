import type { Group } from '../api/types'

const subscripts = '₀₁₂₃₄₅₆₇₈₉'
export const formulaText = (formula: string) => formula.replace(/[0-9]/g, digit => subscripts[Number(digit)])
const normalized = (s: string) => s.replace(/[₀-₉]/g, d => String(subscripts.indexOf(d))).trim().toLowerCase()
export const groupKey = (group: Group) => group.task + '/' + group.composition
export const perPage = 12

/** Explicit task IDs scope compositions. Conventional formula searches have just one list. */
export function compositionGroups(groups: Group[], task: string | null, term: string, order: 'formula' | 'count') {
  const filter = normalized(term)
  return groups.filter(group => (task === null || group.task === task) &&
    (!filter || normalized(group.composition).includes(filter) || (task === null && normalized(group.task).includes(filter)))
  ).sort((a, b) => Number(a.composition === 'unclassified') - Number(b.composition === 'unclassified')
    || (order === 'count' ? b.attempted - a.attempted : 0)
    || a.composition.localeCompare(b.composition, 'en', { numeric: true }) || a.task.localeCompare(b.task))
}
