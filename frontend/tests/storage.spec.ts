import { mkdir, mkdtemp, readFile, rm, truncate, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test as base, expect } from './session'

const test = base.extend({
  serverEnv: async ({}, use) => {
    const root = await mkdtemp(join(tmpdir(),'cryox-files-'))
    try {
      const workspace = join(root, 'work')
      const config = join(root, 'agent.json')
      await writeFile(config, JSON.stringify({workspace, models:{}, supervisor:'session'}), {mode:0o600})
      await writeFile(join(root, 'buildcell'), '#!/bin/sh\nexit 1\n', {mode:0o700})
      const cell = '%BLOCK LATTICE_CART\n4 0 0\n0 4 0\n0 0 4\n%ENDBLOCK LATTICE_CART\n%BLOCK POSITIONS_FRAC\nSi 0 0 0\n%ENDBLOCK POSITIONS_FRAC\n'
      await writeFile(join(root, 'ap'), "#!/bin/sh\ncat > sample.cell <<'EOF'\n" + cell + 'EOF\n', {mode:0o700})
      await mkdir(join(root,'data'),{mode:0o700})
      await use({ CRYOX_AGENT_CONFIG: config, PATH: root + ':' + process.env.PATH, TEST_ROOT: root })
    } finally { await rm(root, { recursive: true, force: true }) }
  },
})

test.skip(process.platform !== 'linux' || process.env.CRYOX_STORAGE_GUI !== '1', 'Requires an installed local agent. Uses a private fixture calculator.')

test('authorize, select folder, submit, browse, view and restore a named experiment', async ({ page, launch, serverEnv }) => {
  test.setTimeout(100_000)
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  const root = serverEnv.TEST_ROOT!
  const drive = join(root,'data')
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await page.locator('.toolbar .language').click()
  await expect(page.locator('.toolbar .environment')).toHaveText('Linux', {timeout:30_000})
  await page.getByRole('button',{name:'Environments', exact:true}).first().click()
  await page.getByRole('button',{name:'Add storage location'}).click()
  await page.locator('[data-test=storage-root]').fill(drive)
  page.once('dialog', d => d.accept())
  await page.getByText('Check and authorize').click()
  await expect(page.locator('.storage-location').filter({hasText:drive})).toContainText('Authorized')
  await page.getByRole('button',{name:'Overview', exact:true}).first().click()
  await page.locator('.screen-head .primary').click()
  const next = page.locator('[data-test=next]')
  await page.locator('[data-test=name]').fill('硅 试验')
  const path = page.locator('[data-test=storage-path]')
  const actual = page.locator('[data-test=actual-directory]')
  await expect(actual).toContainText(root+'/work/硅 试验-')
  await path.fill('../escape')
  await expect(page.locator('.storage-field [role=alert]')).toBeVisible()
  await path.fill(drive)
  const environment = page.locator('form select').first()
  const original = await environment.inputValue()
  await environment.selectOption('demo')
  await expect(path).toHaveCount(0)
  await environment.selectOption(original)
  await expect(path).toHaveValue('')
  await page.getByRole('button',{name:'Browse',exact:true}).click()
  await page.locator('.el-dialog .storage-location').filter({hasText:drive}).getByText('Open').click()
  await page.getByText('New folder').click()
  await page.getByLabel('Folder name').fill('课题 A')
  await page.getByText('Create and open').click()
  await expect(page.locator('.storage-browser')).toContainText(drive+'/课题 A')
  await page.getByText('Use this folder').click()
  await expect(path).toHaveValue(drive+'/课题 A')
  await expect(actual).toContainText(drive+'/课题 A/硅 试验-')
  const folder = await actual.innerText()
  await next.click()
  await page.locator('[data-test=formulas]').fill('Si')
  await page.locator('[data-test=attempts]').fill('1')
  await next.click()
  await next.click()
  await expect(page.locator('.readout')).toContainText(folder)
  const response = page.waitForResponse(r => r.url().endsWith('/experiments') && r.request().method()==='POST')
  await next.click()
  const result = await response
  const row = await result.json()
  expect(result.ok(), row.detail).toBeTruthy()
  expect(row.experiment_dir).toBe(folder)
  expect(row.settings.storage).toBeUndefined()
  await expect(page.locator('.run-table .badge')).toHaveText('Completed', {timeout:30_000})
  const panel = page.locator('.experiment-files')
  await expect(panel).toContainText(folder)
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
  await panel.getByTitle('Copy full path · Structures').click()
  await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(row.output_dir)
  await page.locator('[data-test=browse-files]').click()
  const dialog = page.locator('.file-dialog')
  await dialog.getByRole('button',{name:/Structures/}).click()
  await dialog.getByRole('button',{name:'Si',exact:true}).click()
  await dialog.getByRole('button',{name:'generation'}).click()
  await dialog.getByText('Preview',{exact:true}).click()
  await expect(dialog.locator('pre')).toContainText('LATTICE_CART')
  await dialog.getByRole('button',{name:'3D',exact:true}).click()
  await expect(dialog.locator('.canvas canvas')).toHaveCount(1)
  const saved = page.waitForEvent('download')
  await dialog.getByRole('button',{name:/Download/}).click()
  const download = await saved
  const disk = await readFile(join(row.output_dir,'Si/generation',download.suggestedFilename()))
  expect(await readFile(await download.path())).toEqual(disk)
  await dialog.locator('.file-trail button').first().click()
  // A sparse log exercises browser streaming without allocating the entire payload in the test.
  const log = join(row.run_dir, 'Si', 'large.log')
  const size = 32 * 1024 ** 2 + 123
  await writeFile(log, 'start')
  await truncate(log, size)
  await page.evaluate(() => {
    let bytes = 0
    Object.defineProperty(window, 'showSaveFilePicker', {
      value: async () => ({
        createWritable: async () => new WritableStream({
          write(chunk) { bytes += chunk.byteLength },
          close() { document.documentElement.dataset.savedBytes = String(bytes) },
        }),
      }),
    })
  })
  await dialog.getByRole('button',{name:/Run records/}).click()
  await dialog.getByRole('button',{name:'Si',exact:true}).click()
  await dialog.getByRole('row').filter({hasText:'large.log'}).getByText('Download').click()
  await expect(page.locator('html')).toHaveAttribute('data-saved-bytes', String(size), {timeout:30_000})
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await page.locator('.toolbar .language').click()
  await page.locator('.theme-toggle').click()
  await page.setViewportSize({width:390,height:840})
  await expect(panel).toContainText('数据与文件')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  await page.setViewportSize({width:1440,height:960})
  await page.locator('.toolbar .language').click()
  await page.locator('details').filter({hasText:'Forget locally'}).locator('summary').click()
  page.once('dialog', d => d.accept())
  await page.getByText('Forget locally').click()
  await expect(panel).toHaveCount(0)
  await page.getByRole('button',{name:'Register a run'}).click()
  await page.getByLabel('Absolute directory', {exact:false}).fill(row.run_dir)
  await page.getByRole('button',{name:'Register and sync'}).click()
  await expect(page.locator('main .notice.error')).toContainText('Restore experiment registrations')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.getByRole('button',{name:'Environments', exact:true}).first().click()
  await page.getByText('Restore experiment registrations').click()
  await expect(page.getByText(/Registered · 1/)).toBeVisible({timeout:10000})
  await page.locator('nav button').nth(1).click()
  await expect(panel).toContainText(folder)
  await page.getByRole('button',{name:'Copy',exact:true}).click()
  await expect(path).toHaveValue('')
  expect(errors).toEqual([])
})
