import assert from 'node:assert/strict'
import test from 'node:test'
import { cartesian, color, supercell } from '../src/components/lattice.ts'

const cell = {
  lattice: [[4, 0, 0], [-1, 5, 0], [2, 1, 3]], positions: [[0, 0, 0], [.5, .5, .5]], elements: ['Si', 'O'], volume: 60,
}

test('lattice vectors are rows, including skewed and oblique cells', () => {
  assert.deepEqual(cartesian(cell, [.5, .5, .5]), { x: 2.5, y: 3, z: 1.5 })
  assert.deepEqual(cartesian(cell, [0, 1, 0]), { x: -1, y: 5, z: 0 })
})

test('legend and atom colors preserve two-letter element names and leading zeroes', () => {
  const palette = { Al: 0xbfa6a6, Au: 0xffd123, As: 0x001234 }
  assert.equal(color('As', palette), '#001234')
  assert.notEqual(color('Al', palette), color('Au', palette))
  assert.equal(color('Si', { Si: 0xff0000 }), color('Si'))
})

test('periodic extension keeps twelve distinct edges and atom ordering', () => {
  const { atoms, edges } = supercell(cell, 2)
  assert.equal(atoms.length, 16)
  assert.deepEqual(atoms[15], { x: 7.5, y: 9, z: 4.5, elem: 'O' })
  assert.equal(edges.length, 12)
  assert.equal(new Set(edges.map(edge => JSON.stringify(edge))).size, 12)
  assert.equal(cell.elements.length, 2)
  assert.notEqual(color('O'), color('Si'))
})
