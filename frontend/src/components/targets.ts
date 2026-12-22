/** Convert editable rows to the task YAML representation without expanding joint targets. */
import type { ConditionRule, Conditions, GenerationTask } from '../api/types'

export type TaskRow = { id: string; text: string; values?: Record<string, string> }
export function editTasks(rows: GenerationTask[]): TaskRow[] {
  return rows.map(r => ({
    id: r.task_id, text: r.conditions.formula ?? r.conditions.elements?.join(' ') ?? '',
    ...(r.generation_mode === 'property' ? { values: Object.fromEntries(Object.entries(r.conditions)
      .map(([k, v]) => [k, Array.isArray(v) ? v.join(' ') : String(v ?? '')])) } : {}),
  }))
}

const reservedIds = new Set(['inputs', 'submissions', 'run.json', 'local-execution.json', 'worker.sbatch'])

export function validTaskId(id: string) {
  return /^[A-Za-z0-9][A-Za-z0-9_.()-]{0,127}$/.test(id) && !reservedIds.has(id)
}

export function targetRange(rule: ConditionRule) {
  const min = rule.min != null ? '≥ ' + rule.min : rule.exclusiveMin != null ? '> ' + rule.exclusiveMin : ''
  const max = rule.max != null ? '≤ ' + rule.max : ''
  return [min, max].filter(Boolean).join(' · ')
}

function elements(text: string) {
  return text.split(/[\s,，;；-]+/).filter(Boolean)
}

function conditions(row: TaskRow, mode: string): Conditions {
  if (mode === 'formula') return { formula: row.text.trim() }
  if (mode === 'chemical_system') return { elements: elements(row.text) }
  if (mode !== 'property') return {}
  const result: Conditions = {}
  for (const [key, raw] of Object.entries(row.values ?? {})) {
    const value = raw.trim()
    if (value) result[key] = key === 'formula' ? value : key === 'elements' ? elements(value) : Number(value)
  }
  return result
}

export function taskRows(rows: TaskRow[], mode: string): GenerationTask[] {
  return rows.map(row => ({ task_id: row.id.trim(), generation_mode: mode, conditions: conditions(row, mode) }))
}

export function invalidTarget(row: TaskRow, rules: ConditionRule[]) {
  const values = row.values ?? {}
  if (!rules.length || Object.keys(values).some(key => !rules.some(rule => rule.key === key))) return 'model'
  return rules.find(rule => {
    const raw = values[rule.key]?.trim()
    if (!raw) return true
    if (rule.type === 'elements') {
      const list = elements(raw)
      return !list.length || list.length !== new Set(list).size || list.some(e => !/^[A-Z][a-z]?$/.test(e))
    }
    if (rule.type === 'formula') return false // Core parses and checks the full cell composition.
    const n = Number(raw)
    return !/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(raw) || !Number.isFinite(n)
      || (rule.type === 'integer' && !Number.isSafeInteger(n)) || (rule.min != null && n < rule.min)
      || (rule.exclusiveMin != null && n <= rule.exclusiveMin) || (rule.max != null && n > rule.max)
  })?.key
}

// Targets cannot contain line breaks. Quoted element lists may contain commas.
function columns(line: string, delimiter: string, index: number) {
  const out: string[] = []
  let value = '', quoted = false, ended = false
  for (let i = 0; i < line.length; i++) {
    const c = line[i]
    if (!quoted && c === delimiter) {
      out.push(value.trim())
      value = ''
      ended = false
    } else if (c === '"') {
      if (quoted && line[i + 1] === '"') { value += '"'; i++ }
      else if (quoted) { quoted = false; ended = true }
      else if (value.trim() || ended) throw Error(String(index))
      else quoted = true
    } else if (ended && c.trim()) throw Error(String(index))
    else value += c
  }
  if (quoted) throw Error(String(index))
  return [...out, value.trim()]
}

/** CSV headers use the same keys as YAML. Pasted spreadsheets may omit the header and task IDs. */
export function parseTargets(text: string, rules: ConditionRule[], file = false): TaskRow[] {
  const lines = text.replace(/^\uFEFF/, '').trimEnd().split(/\r\n?|\n/)
  if (lines.length > 10001 || !rules.length || !lines[0]?.trim()) throw Error('1')
  const delimiter = lines[0].includes('\t') ? '\t' : ','
  const keys = rules.map(r => r.key)
  const first = columns(lines[0], delimiter, 1)
  const header = first.some(key => keys.includes(key) || key === 'task_id')
  const columnsWithId = ['task_id', ...keys]
  const names = header ? first : first.length === keys.length ? keys : columnsWithId
  if ((file && !header) || new Set(names).size !== names.length || names.some(k => !columnsWithId.includes(k))
    || !keys.every(k => names.includes(k)) || lines.length === Number(header)) throw Error('1')
  const ids = new Set<string>()
  return lines.slice(Number(header)).map((line, i) => {
    const number = i + 1 + Number(header)
    const values = columns(line, delimiter, number)
    if (values.length !== names.length || i >= 10000) throw Error(String(number))
    const id = names.includes('task_id') ? values[names.indexOf('task_id')] : 'task-' + (i + 1)
    const row = { id, text: '', values: Object.fromEntries(keys.map(key => [key, values[names.indexOf(key)]])) }
    if (invalidTarget(row, rules) || ids.has(id) || !validTaskId(id))
      throw Error(String(number))
    ids.add(id)
    return row
  })
}
