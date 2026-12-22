import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import { availableParallelism, tmpdir } from 'node:os'
import { join } from 'node:path'
import { test as base, expect } from './session'
import { openDrawer } from './editor'

// The private executable emulates only AP file I/O. The client, agent, worker,
// trial supervisor and SQLite synchronization run through their normal entry points.
const fixture = String.raw`#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

folder = Path.cwd()
batch = json.loads(Path("batch.json").read_text())
symbol = batch["formula"]
if sys.argv[2] == "search":
    names = [symbol+"-"+str(n+batch["start"]) for n in range(batch["size"])]
    for name in names:
        Path(name+"-orig.cell").write_text(
            "%BLOCK LATTICE_CART\n4 0 0\n0 4 0\n0 0 4\n%ENDBLOCK LATTICE_CART\n"
            "%BLOCK POSITIONS_FRAC\n"+symbol+" 0 0 0\n%ENDBLOCK POSITIONS_FRAC\n")
else:
    names = [path.stem for path in Path("inputs").glob("*.cell")]
if "--build-only" not in sys.argv:
    point = dict(energy=-1.,forces=[[0.,0.,0.]],stress=[0.]*6)
    Path("endpoints.json").write_text(json.dumps(dict(dtype="float64",initial=point,final=point)))
    for name in names:
        Path(name+".res").write_text(f"TITL {name} 0.001 64 -1 0 0 1 (P1)\nREM ML Relax converged True\n"
            f"CELL 1 4 4 4 90 90 90\nSFAC {symbol}\n{symbol} 1 0 0 0 1\nEND\n")
        print("FIRE: 0 00:00:00 -1 0.05")
`
const realModel = process.env.MATCSG_AUTOMATIC_GUI_MODEL
const test = base.extend({
  serverEnv: async ({}, use) => {
    const root = await mkdtemp(join(tmpdir(), 'matcsg-auto-'))
    try {
      const model = join(root, 'fixture.model')
      const file = join(root, 'agent.json')
      if (realModel) {
        const local = process.env.MATCSG_AUTOMATIC_GUI_LOCAL === '1' && availableParallelism() === 2
          && !!process.env.SYMMETRIX_JIT_CACHE
        if (!process.env.MATCSG_CACHE_DIR || (!process.env.SLURM_JOB_ID && !local)) {
          throw Error('Use private caches and a Slurm allocation or an explicit two-CPU local test')
        }
        await writeFile(file, JSON.stringify({ workspace: join(root, 'work'), models: { MACE: realModel }, supervisor: 'session' }), { mode: 0o600 })
        await use({ MATCSG_AGENT_CONFIG: file })
        return
      }
      await writeFile(file, JSON.stringify({ workspace: join(root, 'work'), models: { Fixture: model }, supervisor: 'session' }), { mode: 0o600 })
      await writeFile(model, 'fake', { mode: 0o600 })
      await writeFile(join(root, 'ap'), fixture, { mode: 0o700 })
      await writeFile(join(root, 'buildcell'), '#!/bin/sh\nexit 1\n', { mode: 0o700 })
      await use({ MATCSG_AGENT_CONFIG: file, MATCSG_CACHE_DIR: join(root, 'cache'), PATH: root+':'+process.env.PATH })
    } finally { await rm(root, { recursive: true, force: true }) }
  },
})

test.skip(process.platform !== 'linux' || (!realModel && process.env.MATCSG_STORAGE_GUI !== '1'),
  'Uses a local Linux compute agent and a private test model')

test('manual defaults, isolated calibration, automatic submit and first verified structure', async ({ page, launch }) => {
  test.setTimeout(realModel ? 640000 : 105000)
  const errors: string[] = []
  let hints = 0
  page.on('request', request => {
    if (request.url().endsWith('/first-ready')) hints++
  })
  page.on('pageerror', e => errors.push(e.message))
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await page.locator('.toolbar .language').click()
  await expect(page.locator('.toolbar .environment')).toHaveText('Linux', { timeout: 30000 })
  await page.locator('#sidebar [data-nav=new]').click()
  const next = page.locator('[data-test=next]')
  await page.locator('[data-test=name]').fill('Scheduled Si')
  await page.locator('[data-test=formulas]').fill('Si')
  await page.locator('[data-test=attempts]').fill('6')
  if (realModel) await page.locator('input[type=file][accept=".cell"]').setInputFiles('../examples/01-prepare-inputs/si.cell')
  await openDrawer(page, 'resources')
  await expect(page.locator('[data-test=mode-manual]')).toHaveAttribute('aria-pressed', 'true')
  await page.locator('[data-test=workers]').fill('3')
  await page.locator('[data-test=mode-auto]').click()
  await expect(page.locator('[data-test=workers]')).toHaveCount(0)
  await page.locator('[data-test=mode-manual]').click()
  await expect(page.locator('[data-test=workers]')).toHaveValue('3')
  await page.locator('[data-test=mode-auto]').click()
  await page.locator('[data-test=auto-cpus]').fill('0')
  await expect(next).toBeDisabled()
  await page.locator('[data-test=auto-cpus]').fill('2')
  await expect(page.locator('[data-test=calibration-time]')).toHaveValue('10')
  if (realModel) await page.locator('.calibration input[type=checkbox]').uncheck()
  const start = page.waitForResponse(r => r.url().endsWith('/calibrations'))
  await page.locator('[data-test=calibration-start]').click()
  const trial = await start
  expect(trial.ok()).toBeTruthy()
  await expect(next).toBeDisabled()
  await expect(page.locator('[data-test=calibration]')).toContainText('Recommendations 1 / 1', { timeout: realModel ? 485000 : 35000 })
  await page.locator('.calibration .readings summary').click()
  await expect(page.locator('.calibration tbody')).toContainText('Si')
  if (process.env.MATCSG_TEST_SCREENSHOT) {
    await page.locator('.toolbar .language').click()
    await expect(page.locator('[data-test=calibration-use]')).toContainText('采用推荐')
    await page.locator('.calibration').screenshot({
      path:process.env.MATCSG_TEST_SCREENSHOT, mask: [page.locator('.calibration code')], maskColor:'#e2e5eb',
    })
    await page.locator('.toolbar .language').click()
  }
  await page.locator('[data-test=auto-cpus]').fill('1')
  await expect(page.locator('.calibration')).toContainText('Settings changed')
  await expect(page.locator('[data-test=calibration-use]')).toHaveCount(0)
  await page.locator('[data-test=auto-cpus]').fill('2')
  await expect(page.locator('.calibration')).not.toContainText('Settings changed')
  await page.locator('[data-test=calibration-use]').click()
  await expect(page.locator('[data-test=auto-summary]')).toContainText('1 / 1', { timeout: 20000 })
  const submit = page.waitForResponse(r => r.url().endsWith('/experiments') && r.request().method()==='POST')
  const available = page.waitForResponse(async response => {
    const created = response.request().method() === 'POST' && response.url().endsWith('/experiments')
    if (!response.ok() || !(created || /\/experiments\/[0-9a-f]+\/status$/.test(response.url()))) return false
    return !!(await response.json()).state?.first_available
  }, {timeout: realModel ? 90000 : 32000})
  await page.locator('[data-test=submit]').click()
  const response = await submit
  if (!response.ok()) throw Error(await response.text())
  await expect(page.locator('[data-test=auto-summary]')).toContainText('First converged structure', {timeout: realModel ? 85000 : 25000})
  await expect(page.locator('[data-test=auto-summary] button')).toHaveText('View structure')
  const state = (await (await available).json()).state
  const first = state.tasks[0].performance.first ?? state.first_available
  expect(first.seconds).toBeGreaterThan(0)
  expect(Date.parse(first.verified)).toBeGreaterThanOrEqual(Date.parse(first.committed))
  expect(state.first_available).toMatchObject({ task: first.task, attempt: first.attempt, committed: first.committed })
  if (realModel) console.log('First available', JSON.stringify({
    hints, committed: first.committed, verified: first.verified, indexed: state.first_available.indexed,
    verified_s: first.seconds, sync_s: (Date.parse(state.first_available.indexed) - Date.parse(first.committed)) / 1000,
  }))
  await page.getByRole('tab',{name:'Resources'}).click()
  await expect(page.locator('[data-test=auto-summary]')).toContainText('1 / 1', { timeout: 10000 })
  await page.getByRole('tab',{name:'Calculation logs'}).click()
  await page.getByRole('combobox',{name:'Source'}).selectOption('performance')
  await expect(page.getByRole('combobox',{name:'Worker'})).toBeVisible()
  await page.getByRole('combobox',{name:'Worker'}).selectOption('1')
  await expect(page.locator('pre').first()).toContainText('decision', {timeout: realModel ? 60000 : 15000})
  await page.locator('.experiment-tabs button').first().click()
  await page.locator('[data-test=auto-summary] button').click()
  await expect(page.locator('.viewer-grid .canvas canvas')).toHaveCount(2, {timeout: 20000})
  if (realModel) {
    await page.reload()
    await expect(page.locator('.run-table .badge')).toHaveText('Completed', { timeout: 95000 })
  }
  expect(errors).toEqual([])
})

test('skip is free and never starts a trial', async ({ page, launch }) => {
  test.skip(!!realModel, 'Covered by the private fixture')
  let attempts = 0
  page.on('request', req => { if (req.url().endsWith('/calibrations')) attempts++ })
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await page.locator('.toolbar .language').click()
  await expect(page.locator('.toolbar .environment')).toHaveText('Linux', { timeout: 30000 })
  await page.locator('#sidebar [data-nav=new]').click()
  await page.locator('[data-test=name]').fill('No trial')
  await page.locator('[data-test=formulas]').fill('Si')
  await openDrawer(page, 'resources')
  await page.locator('[data-test=mode-auto]').click()
  await page.locator('[data-test=calibration-time]').fill('0')
  await expect(page.locator('[data-test=calibration-start]')).toBeDisabled()
  await page.locator('[data-test=calibration-skip]').click()
  await expect(page.locator('[data-test=auto-summary]')).toContainText('Skipped', { timeout: 20000 })
  expect(attempts).toBe(0)
})


test('a lost start response restores the same trial from a saved draft without resubmitting', async ({ page, launch }) => {
  test.skip(!!realModel, 'Uses the private fixture')
  test.setTimeout(85000)
  const submissions: string[] = []
  const searches: string[] = []
  await page.route('**/api/v1/calibrations', async route => {
    const response = await route.fetch()
    if (!response.ok()) throw Error(await response.text())
    submissions.push((await response.json()).id)
    await route.abort('connectionreset')
  })
  page.on('request', req => {
    if (req.url().endsWith('/experiments') && req.method() === 'POST') searches.push(req.url())
  })
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await page.locator('.toolbar .language').click()
  await expect(page.locator('.toolbar .environment')).toHaveText('Linux', { timeout: 30000 })
  await page.locator('#sidebar [data-nav=new]').click()
  const next = page.locator('[data-test=next]')
  await page.locator('[data-test=name]').fill('Reconnect Si')
  await page.locator('[data-test=formulas]').fill('Si')
  await openDrawer(page, 'resources')
  await page.locator('[data-test=mode-auto]').click()
  await page.locator('[data-test=calibration-start]').click()
  await expect(page.locator('.calibration').getByText('Check again')).toBeVisible()
  await expect(next).toBeDisabled()
  expect(submissions).toHaveLength(1)
  await expect(page.locator('.calibration code')).toHaveText(submissions[0])
  const saved = page.waitForResponse(r => r.url().endsWith('/draft') && r.request().method() === 'POST')
  await page.getByRole('button', { name:'Save draft', exact:true }).first().click()
  const response = await saved
  expect(response.ok()).toBeTruthy()
  expect(response.request().postDataJSON().settings.optimization.calibration_id).toBe(submissions[0])
  await page.reload()
  await page.getByRole('button', { name:'Environments', exact:true }).first().click()
  await page.getByRole('tab',{name:'Structure search'}).click()
  await page.getByText(/Return to draft.*Reconnect Si/).click()
  await expect(page.locator('.calibration code')).toHaveText(submissions[0])
  await expect(page.locator('[data-test=calibration-use]')).toContainText('Review with recommendations', { timeout:30000 })
  await page.locator('[data-test=calibration-use]').click()
  await expect(page.locator('[data-test=auto-summary]')).toContainText('1 / 1', { timeout:20000 })
  expect(submissions).toHaveLength(1)
  expect(searches).toHaveLength(0)
})
