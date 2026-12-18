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

test('group numbers and operation counts never shadow each other', () => {
  assert.equal(validValue('SYMMNO', '225'), true)
  assert.equal(validValue('SYMMNO', '231'), false)
  assert.equal(validValue('SYMMOPS', '225'), false)
  for (const text of ['#SYMMNO=3\n#SYMMOPS=1-4', '#SYMM=P1', '#SYMMNO=1,3', '#SYMMOPS = 2']) {
    const result = parseSeed(text)
    assert.ok(result.blocked.has('SYMMOPS') && result.blocked.has('SYMMNO'))
  }
  assert.equal(parseSeed('#SYSTEM=Cubi').values.SYSTEM, 'Cubi')
})

test('only validated pairs are editable and duplicate reversed rules are preserved', () => {
  const valid = parseSeed('#MINSEP=1.0 Na-Cl=2 Cl-Cl=1.5')
  assert.deepEqual(valid.pairs[0], { first:'Na', second:'Cl', distance:'2' })
  assert.equal(valid.values.MINSEP, '1.0')
  for (const raw of ['1 Na-Cl=2 Cl-Na=2.2', '1 C-Xx=2', '1 Si-Si=2-4', '1-3 AUTO']) {
    assert.ok(parseSeed('#MINSEP='+raw).blocked.has('MINSEP'))
  }
})

test('template application cannot inject structures, composition, or rules for other elements', async () => {
  const { mergeSeed } = await import('../src/components/seed.ts')
  const current = '#FORMULA=KCl\r\n#NFORM=1\r\n#MINSEP=1.1\r\n#CUSTOM=keep\r\n'
  const other = '#FORMULA=NaCl\n#NFORM=4\n#MINSEP=1.0 Na-Cl=2\n%BLOCK POSITIONS_ABS\nNa 1 1 1\n%ENDBLOCK\n'
  const result = mergeSeed(current, other, ['KCl'])
  assert.equal(result.complex, true)
  assert.equal(result.incompatible, true)
  assert.equal(result.text, current.replace('NFORM=1', 'NFORM=4'))
  assert.ok(mergeSeed('#SYMMOPS=1-4', '#SYMMNO=225', ['NaCl']).text === '#SYMMNO=225')
})

test('blocks stay opaque and unrelated line endings survive a scalar edit', () => {
  const original = '#NFORM=1\r\n#UNKNOWN=other\n%BLOCK TEST\r\n#MINSEP=1.1\n%ENDBLOCK TEST\r\n'
  assert.ok(parseSeed(original).blocked.has('MINSEP'))
  assert.equal(changeSeed(original,'NFORM','2'), original.replace('NFORM=1','NFORM=2'))
  assert.equal(validValue('SYMMOPS','5-5'),false)
  assert.equal(validValue('SYMMOPS','3-6'),true)
  assert.equal(validValue('SYMMOPS','48-99'),false)
})

test('old agents retain their own directives when a new template needs advanced fields', async () => {
  const {mergeSeed} = await import('../src/components/seed.ts')
  const before = '#NFORM=1\n#SYMMOPS=1-4\n#MINSEP=1\n'
  const source = '#NFORM=4\n#SYMMNO=225\n#SYSTEM=Cubi\n#MINSEP=1.4 Na-Cl=2\n'
  const result = mergeSeed(before, source, ['NaCl'], false)
  assert.equal(result.complex,true)
  assert.equal(result.text,before.replace('NFORM=1','NFORM=4'))
})
