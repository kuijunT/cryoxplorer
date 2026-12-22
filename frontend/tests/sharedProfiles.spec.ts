import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { homedir } from 'node:os'
import type { Page } from '@playwright/test'
import { test, expect } from './localAgent'
import { chooseMethod } from './editor'
import { generatorPaths, installationDefaults, officialModels } from '../src/components/installation'
import type { ResourceEntry } from '../src/api/types'

test.skip(process.platform !== 'linux' || process.env.CRYOX_STORAGE_GUI !== '1', 'Needs a local workbench agent')

async function environments(page: Page, launch: string) {
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await expect(page.locator('.toolbar .environment')).toHaveText('Linux', {timeout:30_000})
  await page.getByRole('button', { name: '计算环境', exact: true }).first().click()
  await page.getByRole('tab', { name: '结构搜索' }).click()
  return page.locator('[data-test=environment-checks]')
}

async function fill(page: Page, entry: ResourceEntry) {
  const setup = page.locator('[data-test=environment-checks]')
  const summary = setup.locator('.setup-summary').filter({ hasText: new RegExp(entry.kind, 'i') })
  await expect(summary).toBeVisible()
  if (await summary.getAttribute('aria-expanded') !== 'true') await summary.press('Enter')
  await setup.getByRole('button', { name: '配置结构生成器', exact: true }).press('Enter')
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByLabel('生成模式')).toHaveCount(0)
  await expect(dialog.locator('[data-test=registration-model]')).toHaveCount(0)
  await expect(dialog.locator('[data-test=resource-model_dir]')).toHaveCount(0)
  await dialog.locator('[data-test=registration-name]').fill(entry.name)
  for (const [key, value] of Object.entries(entry.paths)) {
    await dialog.locator('[data-test=resource-' + key + ']').fill(value.replace(homedir() + '/', '~/'))
  }
  return dialog
}

test('rescan a partial set, explain failures, require one valid model and reset consent after an edit', async ({page,launch}, info) => {
  // Previous Core supported a shared model root but not project discovery.
  await page.route('**/registrations', async route => {
    if (route.request().method() !== 'GET') return route.continue()
    const { generator_project_discovery, ...json } = await (await route.fetch()).json()
    await route.fulfill({json})
  })
  const paths = generatorPaths(installationDefaults, 'mattergen', 'shared')
  let scans = 0
  const writes: string[] = []
  page.on('request', request => {
    if (request.method() === 'POST' && /\/(registrations|experiments|probe)$/.test(request.url())) writes.push(request.url())
  })
  await page.route('**/registrations/preview', async route => {
    const {entry} = route.request().postDataJSON()
    expect(entry).toEqual({kind:'mattergen', mode:'shared', paths, name:'MatterGen-01'})
    scans++
    const models = Object.entries(officialModels.mattergen).flatMap(([mode, ids]) => ids.map(model_id => {
      if (scans > 1 && model_id === 'chemical_system') return {model_id,mode,status:'ready'}
      if (model_id === 'space_group') return {model_id,mode,status:'invalid',reason:'Git LFS pointer: last.ckpt'}
      if (model_id === 'dft_band_gap') return {model_id,mode,status:'invalid',reason:'config.yaml SHA-256 does not match'}
      return {model_id,mode,status:'missing',reason:model_id}
    }))
    await route.fulfill({json:{entry,preview:'test-consent-' + scans,models}})
  })
  await page.setViewportSize({width:1440,height:1850})
  await environments(page,launch)
  const dialog = await fill(page, {kind:'mattergen',name:'MatterGen-01',mode:'shared',paths})
  const action = dialog.locator('[data-test=registration-action]')
  const checklist = dialog.locator('[data-test=model-checklist]')
  await action.press('Enter')
  await expect(checklist).toContainText('0 / 9')
  await expect(action).toBeDisabled()
  await checklist.getByRole('button',{name:'重新识别'}).press('Enter')
  await expect(checklist).toContainText('1 / 9')
  await expect(checklist.locator('[data-state=invalid]')).toHaveCount(2)
  await expect(checklist.locator('[data-state=missing]')).toHaveCount(6)
  await expect(checklist).toContainText('Git LFS 占位文件')
  await expect(checklist).toContainText('config.yaml')
  await expect(action).toBeEnabled()
  await expect(action).toHaveText('保存配置')
  await checklist.screenshot({path:info.outputPath('partial-models.png'), animations:'disabled'})
  await dialog.getByLabel('模型根目录').fill('~/other')
  await expect(checklist).toHaveCount(0)
  await expect(action).toHaveText('识别并校验模型')
  expect(scans).toBe(2)
  expect(writes).toEqual([])
})

test('shared profiles match all targets, respect defaults and block an unavailable model', async ({page,launch}) => {
  await page.route('**/environments/local/generators', async route => {
    const catalog = await (await route.fetch()).json()
    for (const generator of ['mattergen','crystalflow']) {
      const shared_name = generator + '-01'
      for (const [model_id, { mode }] of Object.entries(catalog.generators[generator].models) as [string,{mode:string}][]) {
        const available = model_id !== 'ml_bulk_modulus'
        catalog.profiles.push({name:shared_name+'('+model_id+')',shared_name,generator,model_id,mode,kind:'task',available,
          model_status:available?'ready':'missing',parameters:{},tasks:[],runtime:{device:'cuda'}})
      }
    }
    await route.fulfill({json:catalog})
  })
  await page.route('**/environments/local/diagnostics', route => route.fulfill({json:{checks:[]}}))
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await expect(page.locator('.toolbar .environment')).toHaveText('Linux', {timeout:30_000})
  await page.locator('#sidebar [data-nav=new]').click()
  await page.locator('[data-test=name]').fill('共享参数')
  const choice = page.locator('[data-test=target-model]')
  const profile = page.locator('[data-test=profile]')
  for (const [kind, modes] of Object.entries(officialModels)) {
    for (const [mode, ids] of Object.entries(modes)) {
      await chooseMethod(page, kind + '.' + mode)
      await expect(profile).toBeVisible()
      if (kind === 'mattergen' && mode === 'unconditional') await expect(choice).toHaveValue('mattergen_base')
      for (const model of ids) {
        if (ids.length > 1) await choice.selectOption(model)
        if (model === 'ml_bulk_modulus') {
          await expect(profile).toHaveValue('')
          await expect(profile.locator('option:disabled')).toContainText('缺失')
          await expect(page.getByText(/无需另建配置/)).toBeVisible()
        } else {
          await expect(profile).toHaveValue(kind + '-01(' + model + ')')
          await expect(profile.locator('option:checked')).toHaveText(kind + '-01')
        }
      }
    }
  }
  await chooseMethod(page, 'mattergen.unconditional')
  await expect(choice).toHaveValue('mp_20_base')
  await page.locator('.toolbar .language').click()
  await expect(page.getByLabel('Model profile')).toHaveValue('mattergen-01(mp_20_base)')
})

test('register two installed model families in a disposable workspace without submitting jobs', async ({page, launch, serverEnv}, info) => {
  const input = process.env.CRYOX_SHARED_TEST_PROFILES
  test.skip(!input, 'Requires the two verified profile path sets')
  test.setTimeout(240_000)
  const entries: Record<string,ResourceEntry> = JSON.parse(await readFile(input!, 'utf8'))
  // Mirror one old per-mode entry each so the nonstandard inventory can be discovered.
  const store = join(serverEnv.TEST_ROOT!, 'work', '.cryoxplorer')
  await mkdir(store, { recursive: true, mode: 0o700 })
  const legacy = Object.values(entries).map(({kind,paths}) => {
    const mode = kind === 'mattergen' ? 'chemical_system' : 'formula'
    const {model_root, ...common} = paths
    const name = kind + '-old'
    return [name, {name,kind,mode,paths:{...common,model_dir:join(model_root,officialModels[kind][mode][0])}}]
  })
  await writeFile(join(store,'resources.json'),JSON.stringify(Object.fromEntries(legacy)),{mode:0o600})
  const writes: string[] = []
  page.on('request', request => {
    if (request.method() === 'POST' && /\/(experiments|probe|calibration)$/.test(request.url())) writes.push(request.url())
  })
  await page.setViewportSize({width:1440,height:1840})
  const setup = await environments(page,launch)
  const summaries = setup.locator('[data-test=model-checklist]')
  for (const kind of ['mattergen','crystalflow']) {
    const entry = Object.values(entries).find(row => row.kind === kind)!
    const count = Object.values(officialModels[kind]).flat().length
    const {environment,source_root} = entry.paths
    const dialog = await fill(page,{...entry,paths:{environment,source_root}})
    const discovery = page.waitForRequest(/registrations\/discover$/)
    const action = dialog.locator('[data-test=registration-action]')
    const response = page.waitForResponse(/registrations\/preview$/, { timeout:90_000 })
    await action.click()
    expect(Object.keys((await discovery).postDataJSON()).sort()).toEqual(['environment','kind','source_root'])
    const checked = await response
    expect(checked.ok(), await checked.text()).toBeTruthy()
    const checklist = dialog.locator('[data-test=model-checklist]')
    await expect(checklist.locator('[data-state=ready]')).toHaveCount(count)
    expect(Object.keys((await checked.json()).entry.model_dirs)).toHaveLength(count)
    await expect(dialog.locator('[data-test=project-checks] [data-state=ready]')).toHaveCount(4)
    await expect(dialog.locator('[data-test=resource-model_root]')).toBeHidden()
    expect(await dialog.locator('input:visible').evaluateAll(inputs => inputs.every(i => !i.value.includes('/home/')))).toBeTruthy()
    await dialog.locator('.el-dialog').screenshot({path:info.outputPath(kind+'-form.png'),animations:'disabled'})
    const saving = page.waitForResponse(/registrations$/)
    await action.click()
    expect((await saving).ok()).toBeTruthy()
    await expect(dialog).toHaveCount(0)
    await expect(summaries.locator('[data-state=ready]')).toHaveCount(count,{timeout:30_000})
    await expect(summaries).toContainText(entry.name)
    const refreshed = page.waitForResponse(/generators$/)
    await summaries.getByRole('button',{name:'重新识别'}).click()
    expect((await refreshed).ok()).toBeTruthy()
    await expect(summaries).toHaveAttribute('aria-busy', 'false')
    await expect(summaries.locator('[data-state=ready]')).toHaveCount(count)
    await summaries.screenshot({path:info.outputPath(kind+'-verified.png'),animations:'disabled'})
  }
  await setup.locator('[data-test=target-generator]').selectOption('mattergen')
  await setup.getByLabel('生成模式').selectOption('unconditional')
  await expect(setup.locator('[data-test=check-model]')).toHaveValue('mattergen_base')
  await setup.locator('[data-test=check-model]').selectOption('mp_20_base')
  await expect(setup.getByLabel('生成器配置')).toHaveValue(/\(mp_20_base\)$/)
  await page.getByRole('button',{name:'工作台',exact:true}).first().click()
  await page.setViewportSize({width:1440,height:1050})
  await page.locator('#sidebar [data-nav=new]').click()
  await page.locator('[data-test=name]').fill('材料探索')
  await chooseMethod(page, 'mattergen.unconditional')
  const model = page.locator('[data-test=target-model]')
  await expect(model).toHaveValue('mattergen_base')
  await expect(page.locator('[data-test=profile]')).toHaveValue(/\(mattergen_base\)$/)
  await expect(page.locator('body')).not.toContainText('/home/')
  await expect(page.locator('.el-message')).toHaveCount(0, {timeout:10_000})
  await expect(page.getByText('检查中…',{exact:true})).toHaveCount(0)
  await page.screenshot({path:info.outputPath('experiment-zh.png'),animations:'disabled'})
  await model.selectOption('mp_20_base')
  await expect(page.locator('[data-test=profile]')).toHaveValue(/\(mp_20_base\)$/)
  await chooseMethod(page, 'crystalflow.property')
  await model.selectOption('CSP-mp-calypso-60')
  await expect(page.locator('[data-test=profile]')).toHaveValue(/\(CSP-mp-calypso-60\)$/)
  await page.locator('[data-test=target-formula]').fill('Si3O6')
  await page.locator('[data-test=target-pressure]').fill('10')
  await expect(page.getByText('检查中…',{exact:true})).toHaveCount(0)
  await page.screenshot({path:info.outputPath('experiment-pressure-zh.png'),animations:'disabled'})
  await chooseMethod(page, 'mattergen.unconditional')
  await expect(model).toHaveValue('mp_20_base')
  await page.locator('.toolbar .language').click()
  await page.getByTitle('Switch to dark mode').click()
  await page.setViewportSize({width:480,height:1050})
  await expect(model).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('data-theme','dark')
  await page.screenshot({path:info.outputPath('experiment-en.png'),animations:'disabled'})
  expect(writes).toEqual([])
})
