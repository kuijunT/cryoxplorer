import type { ColorSpec } from '3dmol'
import type { Cell } from '../api/types'

const colors: Record<string, string> = {
  O: '#e9876d', Si: '#658fcb', C: '#515968', Ca: '#577ae0', Ba: '#9276cc',
  Sr: '#49a396', Ti: '#687489', Na: '#5b77db', Cl: '#4bac8a', Mg: '#55a2b4',
  Li: '#9667d2', Fe: '#d6894d', K: '#896ac4', F: '#39a599', Ge: '#318899', H: '#c5d0e0',
}

/** Use the library's Jmol palette for elements without a workbench color. */
export function color(symbol: string, jmol: Record<string, ColorSpec> = {}) {
  if (colors[symbol]) return colors[symbol]
  const value = jmol[symbol]
  return typeof value === 'number' ? '#' + value.toString(16).padStart(6, '0') : '#a564d5'
}

export function cartesian(cell: Cell, frac: number[]) {
  const [x, y, z] = [0, 1, 2].map(k => frac.reduce((sum, v, j) => sum + v * cell.lattice[j][k], 0))
  return { x, y, z }
}

export function supercell(cell: Cell, n: number) {
  const atoms = []
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) for (let k = 0; k < n; k++) {
    for (const [site, f] of cell.positions.entries()) {
      const p = cartesian(cell, [f[0] + i, f[1] + j, f[2] + k])
      atoms.push({ ...p, elem: cell.elements[site] })
    }
  }
  const edges = []
  for (let c = 0; c < 8; c++) for (const axis of [0, 1, 2]) {
    if (c & (1 << axis)) continue
    const a = [0, 1, 2].map(k => c & (1 << k) ? n : 0)
    const b = a.slice()
    b[axis] += n
    edges.push({ start: cartesian(cell, a), end: cartesian(cell, b) })
  }
  return { atoms, edges }
}
