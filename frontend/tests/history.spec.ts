import { readFile } from 'node:fs/promises'
import type { Page } from '@playwright/test'
import type { Catalog } from '../src/api/types'
import { test, expect } from './session'
import { chooseMethod, openDrawer, closeDrawer } from './editor'

test.skip(!process.env.MATCSG_AGENT_CONFIG, 'Requires a private agent workspace')

async function openLinux(page: Page, launch: string) {
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await page.locator('.toolbar .language').click()
  await page.getByRole('heading', { name: 'Overview' }).waitFor()
  await expect(page.locator('.toolbar .environment')).toHaveText('Linux', { timeout: 30_000 })
}

async function register(page: Page, launch: string, path: string) {
  await openLinux(page, launch)
  await page.locator('#sidebar [data-nav=experiments]').click()
  await page.getByRole('button', { name: 'Register a run' }).click()
  await page.getByLabel('Absolute directory', { exact: false }).fill(path)
  await page.getByRole('button', { name: 'Register and sync' }).click()
  await expect(page.locator('.detail-head')).toContainText('Read-only', { timeout: 20_000 })
  await expect(page.getByRole('button', { name: /^Stop$|^Resume$/ })).toHaveCount(0)
  await page.getByRole('tab',{name:'Analysis'}).click()
}

test('Symmetrix CUDA warning follows the selected compute node, not the login host', async ({ page, launch }) => {
  await openLinux(page, launch)
  await page.locator('#sidebar [data-nav=new]').click()
  await page.locator('[data-test=name]').fill('Runtime check')
  await openDrawer(page, 'resources')
  await page.getByLabel('Execution').selectOption({ label: 'Slurm' })
  await page.locator('[data-test=formulas]').fill('Si')
  await openDrawer(page, 'relaxation')
  if (!await page.locator('form .el-switch input').first().isChecked()) await page.locator('form .el-switch').first().click()
  await page.getByRole('combobox', { name: 'Device', exact: true }).selectOption('cuda')
  const warning = page.getByText(/Cannot load libcudart\.so/)
  await expect(warning).toHaveCount(0)
  await openDrawer(page, 'resources')
  const manual = page.getByRole('button', { name: 'Advanced manual entry' })
  if (await manual.isVisible()) await manual.click()
  await page.getByLabel('GPU model and count').fill('gpu:1')
  await page.route('**/environments/*/probe', route => route.fulfill({ json: {
    node: 'test', job: 'mock', core: 'test', python: '3', cpus: 1, visible_gpus: 1,
    tools: { 'libcudart.so': false }, packages: {}, models: {},
  } }))
  page.once('dialog', dialog => dialog.accept())
  await page.getByRole('button', { name: 'Request and check compute node' }).click()
  await openDrawer(page, 'relaxation')
  await expect(warning).toBeVisible()
  await openDrawer(page, 'resources')
  await page.getByLabel('GPU model and count').fill('gpu:2')
  await expect(warning).toHaveCount(0)
})

test('GPU task profile uses registered conditions and validates before any allocation', async ({ page, launch }) => {
  test.skip(!process.env.MATCSG_GPU_PROFILE, 'Requires a registered CUDA generation task profile')
  const submissions: string[] = []
  let catalog: Promise<Catalog> | undefined
  page.on('response', response => {
    if (response.ok() && response.url().endsWith('/generators')) catalog = response.json()
  })
  page.on('request', request => {
    if (request.method() === 'POST' && /\/(experiments|probe)$/.test(request.url())) submissions.push(request.url())
  })
  await openLinux(page, launch)
  await page.locator('#sidebar [data-nav=new]').click()
  const next = page.locator('[data-test=next]')
  await page.locator('[data-test=name]').fill('GPU validation')
  await openDrawer(page, 'resources')
  await page.getByLabel('Execution').selectOption({ label: 'Slurm' })
  await closeDrawer(page)
  const selection = process.env.MATCSG_GPU_PROFILE!
  const methods = page.locator('[data-test=method-picker]')
  await methods.or(page.getByLabel('Input source')).first().waitFor()
  if (await methods.count()) {
    // The single-page editor mounts the selector while the agent is still loading the catalog.
    await expect(methods).toBeEnabled({ timeout: 30_000 })
    if (!catalog) throw Error('The agent did not return a generation catalog')
    const profile = (await catalog).profiles.find(item => item.name === selection)
    if (!profile?.available) throw Error('Missing CUDA registration for the selected profile')
    await chooseMethod(page, profile.generator + '.' + profile.mode)
    await page.locator('[data-test=profile]').selectOption(selection)
  } else await page.getByLabel('Input source').selectOption(selection)
  await expect(page.locator('[data-test=formulas]')).toHaveCount(0)
  await page.locator('[data-test=attempts]').fill('1')
  await openDrawer(page, 'relaxation')
  const relax = page.locator('form .el-switch input').first()
  if (await relax.isChecked()) await page.locator('form .el-switch').first().click()
  await openDrawer(page, 'resources')
  const manual = page.getByRole('button', { name: 'Advanced manual entry' })
  if (await manual.isVisible()) await manual.click()
  await page.getByLabel('GPU model and count').fill('gpu:1')
  const validating = page.waitForResponse(response => response.url().endsWith('/experiments/validate'))
  await next.click()
  const response = await validating
  const plan = await response.json()
  if (!response.ok()) throw Error(plan.detail)
  expect(plan.mode).toBe('generate')
  expect(plan.resources.uses_cuda).toBe(true)
  await expect(page.getByText('Preflight passed. No job has started.')).toBeVisible()
  expect(submissions).toEqual([])
})

test('unverified RES stays out of the ranking and shows the original failure reason', async ({ page, launch }) => {
  test.skip(!process.env.MATCSG_INVALID_RUN, 'Requires a failed run with a missing convergence flag')
  await register(page, launch, process.env.MATCSG_INVALID_RUN!)
  await expect(page.getByText('0 results', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Inspect failed candidates and reasons' }).click()
  await expect(page.getByLabel('Candidate status')).toHaveValue('INVALID')
  await expect(page.getByText(/RES is missing an explicit convergence flag/)).toContainText('Check the AP backend')
  await expect(page.locator('.limited button.link').first()).toBeDisabled()
})

test('mixed results, reverified structure export and a frozen next stage without job submission', async ({ page, launch }) => {
  test.skip(!process.env.MATCSG_MIXED_RUN, 'Requires one converged Si and one unconverged Si result')
  const submissions: string[] = []
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().endsWith('/experiments')) submissions.push(request.url())
  })
  await register(page, launch, process.env.MATCSG_MIXED_RUN!)
  const rows = page.locator('.limited tbody tr')
  await expect(rows).toHaveCount(1)
  await expect(rows.locator('.badge')).toHaveText('Converged')
  await expect(page.getByText(/Fewer converged candidates/)).toBeVisible()
  const filter = page.getByLabel('Candidate status')
  await filter.selectOption('all')
  await expect(rows).toHaveCount(2)
  await expect(rows.locator('.badge')).toHaveText(['Converged', 'Unconverged'])
  await filter.selectOption('ranked')
  await expect(rows).toHaveCount(1)
  await page.getByRole('button', { name: 'Export results' }).click()
  const pending = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download ZIP' }).click()
  const archive = await readFile(await (await pending).path())
  for (const name of ['candidates.csv', 'provenance.json', ...['cell', 'res', 'cif'].map(ext => 'structures/Si/000001.' + ext)]) {
    expect(archive.includes(Buffer.from(name))).toBeTruthy()
  }
  expect(archive.includes(Buffer.from('structures/Si/000002.'))).toBeFalsy()
  await rows.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Match', exact: true }).click()
  await expect(rows.locator('.link')).toHaveText('#1')
  page.once('dialog', dialog => dialog.accept())
  await page.getByRole('button', { name: 'Relax selection' }).click()
  await expect(page.locator('h1')).toHaveText('New experiment')
  await expect(page.getByText(/Frozen input from selected relaxed structures/)).toBeVisible()
  expect(submissions).toEqual([])
})

test('register a read-only run, inspect trajectory data, switch frames and return to comparison', async ({ page, launch }) => {
  test.skip(!process.env.MATCSG_TRAJECTORY_RUN, 'Requires an existing Si run with retained, nonconverged trajectories')
  const errors: string[] = []
  page.on('pageerror', err => errors.push(err.message))
  await register(page, launch, process.env.MATCSG_TRAJECTORY_RUN!)
  await page.getByLabel('Candidate status').selectOption('NONCONVERGED')
  await page.locator('.limited button.link').first().click()
  await expect(page.locator('.viewer-grid .canvas canvas')).toHaveCount(2)
  await page.getByRole('button', { name: 'Trajectory' }).click()
  await expect(page.getByRole('heading', { name: 'Frame 0' })).toBeVisible()
  await page.getByLabel('Property').selectOption('volume')
  await page.getByRole('button', { name: '+', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Frame 1' })).toBeVisible()
  await page.getByLabel('Repeat').selectOption('2')
  await page.getByRole('tab',{name:'Analysis'}).click()
  await expect(page.getByLabel('Candidate status')).toHaveValue('NONCONVERGED')
  await page.getByRole('tab',{name:'Structures'}).click()
  await expect(page.getByRole('heading', { name: 'Frame 1' })).toBeVisible()
  await expect(page.getByLabel('Property')).toHaveValue('volume')
  await expect(page.getByLabel('Repeat')).toHaveValue('2')
  const experiment = await page.locator('.detail-head h1').innerText()
  for (const machine of ['Demo mode', 'Linux']) {
    await page.locator('.toolbar .environment').click()
    await page.locator('button.host-row').filter({hasText:machine}).click()
    await expect(page.locator('.toolbar .environment')).toHaveText(machine, {timeout:30000})
    await expect(page.locator('.toolbar .environment .live')).toHaveCount(1)
    if (machine==='Demo mode') await expect(page.locator('.run-title').filter({hasText:experiment})).toHaveCount(0)
  }
  await page.locator('.run-title').filter({hasText:experiment}).click()
  await expect(page.getByRole('tab',{name:'Structures'})).toHaveAttribute('aria-selected','true')
  await expect(page.getByRole('heading',{name:'Frame 1'})).toBeVisible()
  await page.getByRole('button', { name: 'Compare', exact: true }).click()
  await expect(page.locator('.viewer-grid .canvas canvas')).toHaveCount(2)
  expect(errors).toEqual([])
})
