/** Round-trip all unknown AIRSS lines. Only unambiguous scalar directives are editable. */
export const keys = ['NFORM', 'SYMMOPS', 'SLACK', 'COMPACT', 'VARVOL', 'MINSEP'] as const
export type Key = typeof keys[number]
function readLine(text: string) {
  return text.trim().match(/^#([a-z]+)(?:=(.*))?$/i)
}
export function validValue(key: Key, text: string) {
  if (key === 'COMPACT') return text === 'true'
  if (key === 'NFORM' || key === 'SYMMOPS') {
    if (!/^[1-9]\d*(?:-[1-9]\d*)?$/.test(text)) return false
    const [a, b] = text.split('-').map(Number)
    return Number.isSafeInteger(a) && (b === undefined || (Number.isSafeInteger(b) && a <= b))
  }
  return /^(\d+(\.\d*)?|\.\d+)([Ee][+-]?\d+)?$/.test(text) && Number.isFinite(+text)
    && (key === 'SLACK' ? +text >= 0 : +text > 0)
}

export function parseSeed(seed: string) {
  const lines = seed.split(/\r?\n/)
  const values: Partial<Record<Key, string>> = {}
  const blocked = new Set<Key>()
  const unknown: string[] = []
  for (const line of lines) {
    if (!line.trim()) continue
    const result = readLine(line)
    const key = result?.[1].toUpperCase() as Key
    if (!keys.includes(key)) {
      unknown.push(line)
      continue
    }
    const value = key === 'COMPACT' && result?.[2] === undefined ? 'true' : result?.[2] ?? ''
    if (key in values || blocked.has(key) || !validValue(key, value)) {
      blocked.add(key)
      delete values[key]
      unknown.push(line)
    } else values[key] = value
  }
  return { values, blocked, unknown }
}

export function changeSeed(seed: string, key: Key, value: string) {
  const lines = seed.split(/\r?\n/)
  const eol = seed.includes('\r\n') ? '\r\n' : '\n'
  const index = lines.findIndex(line => readLine(line)?.[1].toUpperCase() === key)
  const line = key === 'COMPACT' ? '#COMPACT' : `#${key}=${value}`
  if (index >= 0) lines.splice(index, 1, ...(value ? [line] : []))
  else if (value) lines.splice(lines.at(-1) === '' ? lines.length - 1 : lines.length, 0, line)
  return lines.join(eol)
}
