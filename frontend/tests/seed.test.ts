import assert from 'node:assert/strict'
import test from 'node:test'
import { changeSeed, parseSeed, validValue } from '../src/components/seed.ts'

test('updates a single AIRSS directive without losing CRLF, exotic rules or blocks', () => {
  const input = '#FORMULA=Ge\r\n#NFORM=1-3\r\n#MINSEP=Si-Si=2.0\r\n%BLOCK IONIC_CONSTRAINTS\r\n  1 2\r\n'
  const parsed = parseSeed(input)
  assert.equal(parsed.values.NFORM, '1-3')
  assert.ok(parsed.blocked.has('MINSEP'))
  assert.equal(parsed.unknown.length, 4)
  assert.equal(changeSeed(input, 'NFORM', '4'), input.replace('1-3', '4'))
  const compact = changeSeed(input, 'COMPACT', 'true')
  assert.equal(parseSeed(compact).values.COMPACT, 'true')
  assert.equal(changeSeed(compact, 'COMPACT', ''), input)
})

test('preserves duplicate directives and does not expose ambiguous scalar values', () => {
  const parsed = parseSeed('#nform=1\n#NFORM=4\n#COMPACT\n#custom=hello\n')
  assert.equal(parsed.values.NFORM, undefined)
  assert.ok(parsed.blocked.has('NFORM'))
  assert.ok(parsed.unknown.includes('#custom=hello'))
})

test('ranges, physical units and finite values', () => {
  for (const range of ['0', '4-1', '2.4', '1-', '-9', 'NaN', '1e4']) assert.equal(validValue('NFORM', range), false)
  assert.equal(validValue('SYMMOPS', '2-4'), true)
  assert.equal(validValue('MINSEP', '2.25'), true)
  assert.equal(validValue('SLACK', '0'), true)
  assert.equal(validValue('VARVOL', '0'), false)
  assert.equal(validValue('VARVOL', '1e999'), false)
  assert.equal(validValue('MINSEP', '-0.001'), false)
})
