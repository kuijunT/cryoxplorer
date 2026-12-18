/** Structured edits are limited to unambiguous, single-line buildcell directives. */
export const keys = ['NFORM', 'SYMMOPS', 'SYMMNO', 'SYSTEM', 'SLACK', 'COMPACT', 'VARVOL', 'MINSEP'] as const
export const systems = ['Tric', 'Mono', 'Orth', 'Tetra', 'Rhom', 'Hexa', 'Cubi']
export type Key = typeof keys[number]
export type Pair = { first: string; second: string; distance: string }
export type SeedDraft = {
  edits: Partial<Record<Key, string>>
  pairs: Pair[]
  symmetry: 'SYMMOPS' | 'SYMMNO' | ''
}
const elements = new Set(('H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr ' +
  'Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn ' +
  'Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og').split(' '))

function readLine(text: string) {
  return text.trim().match(/^#([a-z]+)(?:=(.*))?$/i)
}
export function validValue(key: Key, text: string) {
  if (key === 'COMPACT') return text === 'true'
  if (key === 'SYSTEM') return systems.includes(text)
  if (key === 'SYMMNO') return /^[1-9]\d{0,2}$/.test(text) && Number(text) <= 230
  if (key === 'NFORM' || key === 'SYMMOPS') {
    if (!/^[1-9]\d*(?:-[1-9]\d*)?$/.test(text)) return false
    const [a, b] = text.split('-').map(Number)
    if (key === 'SYMMOPS') {
      const end = b ?? a
      return end <= 48 && [1,2,3,4,6,8,12,16,24,48].some(n => a <= n && n <= end)
    }
    return Number.isSafeInteger(a) && (b === undefined || (Number.isSafeInteger(b) && a <= b))
  }
  return /^(\d+(\.\d*)?|\.\d+)([Ee][+-]?\d+)?$/.test(text) && Number.isFinite(+text)
    && (key === 'SLACK' ? +text >= 0 : +text > 0)
}

export function validPairs(pairs: Pair[]) {
  const seen = new Set<string>()
  for (const { first, second, distance } of pairs) {
    const id = [first, second].sort().join('-')
    if (!elements.has(first) || !elements.has(second) || !validValue('MINSEP', distance) || seen.has(id)) return false
    seen.add(id)
  }
  return true
}

function parsePairs(tokens: string[]) {
  const pairs: Pair[] = []
  for (const token of tokens) {
    const match = token.match(/^([A-Z][a-z]?)-([A-Z][a-z]?)=(.+)$/)
    if (!match) return
    pairs.push({ first: match[1], second: match[2], distance: match[3] })
  }
  return validPairs(pairs) ? pairs : undefined
}

export function minsep(value: string, pairs: Pair[]) {
  return [value, ...pairs.map(p => p.first + '-' + p.second + '=' + p.distance)].join(' ')
}

export function parseSeed(seed: string) {
  const values: Partial<Record<Key, string>> = {}
  const blocked = new Set<Key>()
  const unknown: string[] = []
  let pairs: Pair[] = []
  let inBlock = false
  for (const line of seed.split(/\r?\n/)) {
    if (!line.trim()) continue
    const result = readLine(line)
    const key = (result?.[1] ?? line.trim().match(/^#\s*([a-z]+)/i)?.[1])?.toUpperCase() as Key
    if (/^\s*%block\b/i.test(line)) inBlock = true
    if (inBlock) {
      if (keys.includes(key)) blocked.add(key)
      unknown.push(line)
      if (/^\s*%endblock\b/i.test(line)) inBlock = false
      continue
    }
    if (!keys.includes(key)) {
      if (String(key) === 'SYMM') blocked.add('SYMMNO')
      if (String(key) === 'NOCOMPACT') blocked.add('COMPACT')
      unknown.push(line)
      continue
    }
    let value = key === 'COMPACT' && result && result[2] === undefined ? 'true' : result?.[2] ?? ''
    if (key === 'MINSEP') {
      const [base, ...tokens] = value.split(/\s+/)
      const parsed = parsePairs(tokens)
      if (parsed) {
        value = base
        pairs = parsed
      } else blocked.add(key)
    }
    if (key in values || blocked.has(key) || !validValue(key, value)) {
      blocked.add(key)
      unknown.push(line)
    } else values[key] = value
  }
  if ((values.SYMMNO && values.SYMMOPS) || blocked.has('SYMMNO') || blocked.has('SYMMOPS')) {
    blocked.add('SYMMNO')
    blocked.add('SYMMOPS')
  }
  for (const key of blocked) delete values[key]
  if (blocked.has('MINSEP')) pairs = []
  return { values, pairs, blocked, unknown }
}

export function changeSeed(seed: string, key: Key, value: string) {
  const lines = seed.split(/(?<=\n)/)
  const index = lines.findIndex(line => readLine(line)?.[1].toUpperCase() === key)
  const directive = key === 'COMPACT' ? '#COMPACT' : '#' + key + '=' + value
  if (index < 0) {
    if (!value || !seed) return value ? directive : seed
    const eol = seed.match(/\r?\n/)?.[0] ?? '\n'
    const block = lines.findIndex(line => /^\s*%block\b/i.test(line))
    if (block >= 0) {
      lines.splice(block, 0, directive + eol)
      return lines.join('')
    }
    return seed.endsWith('\n') ? seed + directive + eol : seed + eol + directive
  }
  if (value) lines[index] = directive + (lines[index].match(/\r?\n$/)?.[0] ?? '')
  else lines.splice(index, 1)
  return lines.join('')
}

export function seedValues(text: string) {
  const { values, pairs } = parseSeed(text)
  if (values.MINSEP) values.MINSEP = minsep(values.MINSEP, pairs)
  return values
}

/** Keep the destination's formula, structural blocks and unrecognized directives. */
export function mergeSeed(current: string, template: string, formulas: string[], extended = true) {
  const before = parseSeed(current)
  const incoming = parseSeed(template)
  const previous = seedValues(current)
  const values = seedValues(template)
  const incompatible = incoming.pairs.some(p => !formulas.length || formulas.some(formula => {
    const elements = new Set(formula.match(/[A-Z][a-z]?/g))
    return !elements.has(p.first) || !elements.has(p.second)
  }))
  const group = !!(incoming.values.SYMMNO || before.values.SYMMNO)
  const hasPairs = !!(incoming.pairs.length || before.pairs.length)
  let text = current
  for (const key of keys) {
    if (!extended && (key === 'SYSTEM' || (group && key.startsWith('SYMM')) || (hasPairs && key === 'MINSEP'))) continue
    if (before.blocked.has(key) || incoming.blocked.has(key) || (key === 'MINSEP' && incompatible)) continue
    if (values[key] !== previous[key]) text = changeSeed(text, key, values[key] ?? '')
  }
  return {
    text, incompatible, hasPairs,
    complex: !!(before.unknown.length || incoming.unknown.length || before.blocked.size || incoming.blocked.size
      || !extended && (group || hasPairs || values.SYSTEM)),
  }
}
