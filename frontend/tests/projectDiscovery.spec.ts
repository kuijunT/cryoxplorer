import type { Page } from '@playwright/test'
import { test, expect } from './localAgent'
import { officialModels, projectModels } from '../src/components/installation'
import type { ProjectReport, ResourceEntry } from '../src/api/types'

test.skip(process.platform !== 'linux' || process.env.MATCSG_STORAGE_GUI !== '1', 'Needs a local workbench agent')

const mg = '~/packages/mattergen'
const env = '~/matcsg-envs/mattergen'
const inventory = env + '/inventory.json'

function detection(kind: string, source_root: string): ProjectReport {
  const model_root = projectModels(source_root, kind)
  const environment = '~/matcsg-envs/' + kind
  const models: ProjectReport['models'] = Object.entries(officialModels[kind]).flatMap(([mode, ids]) =>
    ids.map(model_id => ({mode, model_id, status: 'ready', model_dir: model_root + '/' + model_id})))
  const ok = { state:'ready' } as const
  return {
    checks: { environment:ok, source_root:ok, adapter:ok, environment_file:ok, model_root:ok },
    paths: { environment, source_root, model_root, environment_file:environment+'/inventory.json' },
    model_dirs: Object.fromEntries(models.map(row => [row.model_id, row.model_dir!])),
    models, interpreters:[environment],
  }
}

async function openSetup(page: Page, launch: string, generator: string, english = false) {
  const posts: string[] = []
  page.on('request', request => {
    if (request.method()==='POST' && /\/(probe|experiments|registrations|calibration)$/.test(request.url())) posts.push(request.url())
  })
  await page.route('**/registrations', async route => {
    if (route.request().method() !== 'GET') return route.abort()
    const data = await (await route.fetch()).json()
    await route.fulfill({json:{ ...data, interpreters:[env, '~/matcsg-envs/crystalflow'] }})
  })
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await expect(page.locator('.toolbar .environment')).toHaveText('Linux', {timeout:30_000})
  if (english) {
    await page.locator('.toolbar .language').click()
    await page.getByTitle('Switch to dark mode').click()
  }
  await page.getByRole('button',{name:english?'Environments':'计算环境',exact:true}).first().click()
  await page.getByRole('tab',{name:english?'Structure search':'结构搜索'}).click()
  await page.locator('.setup-summary').filter({hasText:generator}).press('Enter')
  return posts
}

test('automatic paths, partial save preview, override, repair and restore without losing edits', async ({ page, launch }, info) => {
  const requests: Record<string,string>[] = []
  const entries: ResourceEntry[] = []
  const report = detection('mattergen',mg)
  for (const model of report.models) {
    const id = model.model_id
    if (id === 'chemical_system_energy_above_hull') Object.assign(model, { status:'invalid', reason:'Git LFS pointer: last.ckpt' })
    if (id === 'dft_mag_density_hhi_score') Object.assign(model, {status:'missing', reason:'config.yaml'})
    if (model.status !== 'ready') delete report.model_dirs[id]
  }
  report.model_dirs.mattergen_base = mg + '/model/mattergen_base'
  await page.route('**/registrations/discover', async route => {
    const body = route.request().postDataJSON()
    requests.push(body)
    await route.fulfill({json:{...report, paths:{...report.paths, ...body, kind:undefined}}})
  })
  await page.route('**/registrations/preview', async route => {
    const {entry} = route.request().postDataJSON()
    entries.push(entry)
    await route.fulfill({json:{entry,preview:'approval',models:report.models}})
  })
  const posts = await openSetup(page,launch,'MatterGen')
  await page.setViewportSize({width:1440,height:2550})
  await page.getByRole('button',{name:'配置结构生成器',exact:true}).press('Enter')
  const dialog = page.getByRole('dialog',{name:'配置结构生成器'})
  const action = dialog.locator('[data-test=registration-action]')
  const advanced = dialog.locator('[data-test=project-advanced]')
  await expect(dialog.getByLabel('配置名称')).toHaveValue('MatterGen-01')
  await expect(dialog.getByLabel('Python 环境目录')).toHaveValue(env)
  await expect(dialog.locator('input:visible')).toHaveCount(3)
  await dialog.getByLabel('配置名称').fill('Lab-01')
  await dialog.getByLabel('MatterGen 项目目录').fill(mg)
  await action.press('Enter')
  await expect(action).toHaveText('保存配置')
  await expect(dialog.locator('[data-test=model-checklist]')).toContainText('7 / 9')
  await expect(dialog).toContainText('Git LFS 占位文件')
  await expect(dialog).toContainText('缺少 config.yaml')
  await expect(advanced).not.toHaveAttribute('open','')
  expect(requests[0]).toEqual({kind:'mattergen',source_root:mg,environment:env})
  expect(entries[0].model_dirs).toEqual(report.model_dirs)
  await dialog.locator('.el-dialog').screenshot({path:info.outputPath('project-partial-zh.png'),animations:'disabled'})
  await dialog.getByRole('button',{name:'补齐权重'}).press('Enter')
  const installer = page.getByRole('dialog',{name:/安装助手/})
  await expect(installer.locator('[data-test=install-supplement]')).toHaveAttribute('aria-pressed','true')
  await expect(installer.locator('.model-choices input:checked')).toHaveCount(1)
  await expect(installer.getByLabel('chemical_system_energy_above_hull')).toBeChecked()
  await installer.getByLabel('已有模型，仅检查完整性').check()
  await installer.getByLabel('自行选择模型').check()
  await expect(installer.getByLabel('chemical_system_energy_above_hull')).toBeChecked()
  await expect(installer.getByText(/checkpoints\/last.ckpt/).first()).toBeVisible()
  await installer.getByLabel('下载方式').selectOption('direct')
  await installer.locator('[data-test=install-plan]').click()
  const code = installer.locator('pre.code')
  await expect(code).toContainText('weights[chemical_system_energy_above_hull]')
  await expect(code).toContainText('media.githubusercontent.com')
  await expect(code).not.toContainText(/git clone|lfs pull|uv pip|uv venv|weights\[chemical_system\]/)
  await installer.locator('[data-test=confirm-install-step]').click()
  await installer.getByText('返回配置并重新检查').click()
  await expect(installer).toHaveCount(0)
  await expect(action).toHaveText('保存配置')
  await expect(dialog.getByLabel('配置名称')).toHaveValue('Lab-01')
  await advanced.locator('summary').first().press('Enter')
  await expect(dialog.getByLabel('模型根目录')).toHaveValue(mg+'/checkpoints')
  await expect(dialog.getByLabel('环境依赖清单文件（JSON）')).toHaveValue(inventory)
  await dialog.getByLabel('模型根目录').fill('~/shared/weights')
  await dialog.getByLabel('环境依赖清单文件（JSON）').fill('~/shared/env.json')
  await action.click()
  await expect(action).toHaveText('保存配置')
  expect(requests.at(-1)).toMatchObject({model_root:'~/shared/weights',environment_file:'~/shared/env.json'})
  await dialog.getByRole('button',{name:'恢复自动识别'}).press('Enter')
  await expect(action).toHaveText('保存配置')
  expect(requests.at(-1)).toEqual(requests[0])
  await advanced.getByText('查看每个模型的实际目录').press('Enter')
  await expect(advanced.getByText(mg+'/model/mattergen_base')).toBeVisible()
  await dialog.locator('.el-dialog').screenshot({path:info.outputPath('project-advanced-zh.png'),animations:'disabled'})
  expect(posts).toEqual([])
})


test('missing inventory, connector and source each open just the matching repair step', async ({page,launch},info) => {
  const report = detection('mattergen', mg)
  report.checks.environment_file = {state:'missing',reason:'Missing environment_file: ' + inventory}
  report.checks.source_root = {state:'invalid',reason:'Unsupported source revision',expected:'92423660a8bd70e83679086e88f88596d484dc16'}
  report.checks.adapter = {state:'missing',reason:'matcsg_mattergen.py'}
  await page.route('**/registrations/discover', route => route.fulfill({json:report}))
  const posts = await openSetup(page,launch,'MatterGen')
  await page.setViewportSize({width:1240,height:2550})
  await page.getByRole('button',{name:'配置结构生成器',exact:true}).click()
  const form = page.getByRole('dialog',{name:'配置结构生成器'})
  await form.getByLabel('MatterGen 项目目录').fill(mg)
  await form.getByRole('button',{name:'检查安装情况'}).press('Enter')
  await expect(form.locator('[data-test=project-advanced]')).toHaveAttribute('open','')
  await expect(form.locator('[data-test=project-checks]')).toContainText('92423660')
  await expect(form.getByRole('button',{name:'保存配置'})).toHaveCount(0)
  await form.locator('.el-dialog').screenshot({path:info.outputPath('project-repairs-zh.png'),animations:'disabled'})
  for (const [label, snippet] of [['生成环境清单','uv pip check'],['查看安装步骤','--no-deps'],['查看兼容版本','git clone']]) {
    const response = page.waitForResponse(/installation\/plan$/)
    await form.getByRole('button',{name:label}).press('Enter')
    const helper = page.getByRole('dialog',{name:/安装助手/})
    if (label!=='生成环境清单') await helper.locator('[data-test=install-plan]').click()
    expect((await (await response).json()).guide).toHaveLength(1)
    await expect(helper.locator('pre.code')).toContainText(snippet)
    await expect(helper.locator('pre.code')).not.toContainText(/uv venv|curl /)
    if (label==='生成环境清单') {
      await expect(helper.locator('pre.code')).not.toContainText('pip install')
      await expect(helper.locator('pre.code')).toContainText('inventory.json')
      await helper.locator('.el-dialog').screenshot({path:info.outputPath('project-inventory-zh.png'),animations:'disabled'})
    }
    await page.keyboard.press('Escape')
    await expect(helper).toHaveCount(0)
    await expect(form.getByLabel('MatterGen 项目目录')).toHaveValue(mg)
  }
  expect(posts).toEqual([])
})

test('narrow dark CrystalFlow setup, external link copy, offline archive and verify only', async ({page,launch,context},info) => {
  const project = '~/packages/crystalflow'
  const report = detection('crystalflow', project)
  await page.route('**/registrations/discover', route => route.fulfill({json:report}))
  await page.route('**/registrations/preview', route => route.fulfill({json:{
    entry:route.request().postDataJSON().entry,preview:'ready',models:report.models,
  }}))
  const posts = await openSetup(page,launch,'CrystalFlow',true)
  await page.setViewportSize({width:390,height:1950})
  await page.getByRole('button',{name:'Configure structure generator',exact:true}).press('Enter')
  const form = page.getByRole('dialog',{name:'Configure structure generator'})
  await form.getByLabel('CrystalFlow project folder').fill(project)
  await form.getByRole('button',{name:'Check installation'}).press('Enter')
  await expect(form).toContainText('4 / 4')
  await expect(form.getByRole('button',{name:'Save configuration'})).toBeEnabled()
  expect(await form.locator('.el-dialog').evaluate(el=>el.scrollWidth-el.clientWidth)).toBeLessThanOrEqual(1)
  await form.locator('.el-dialog').screenshot({path:info.outputPath('project-crystalflow-en.png'),animations:'disabled'})
  await form.getByRole('button',{name:/Installation guide/}).press('Enter')
  const helper = page.getByRole('dialog',{name:/Installation assistant/})
  await helper.locator('[data-test=install-supplement]').press('Enter')
  const link = 'https://github.com/ixsluo/CrystalFlow/releases/download/v1.0.0-alpha.1/ckpt-v1.0.0.zip'
  await expect(helper.getByRole('link',{name:/Model ZIP/})).toHaveAttribute('href',link)
  await context.grantPermissions(['clipboard-read','clipboard-write'])
  await helper.getByRole('button',{name:'Copy link · Model ZIP'}).press('Enter')
  expect(await page.evaluate(()=>navigator.clipboard.readText())).toBe(link)
  await expect(helper.locator('[data-test=model-checklist]')).toContainText('4 / 4')
  await helper.locator('[data-test=install-supplement]').click()
  await helper.locator('.el-dialog').screenshot({path:info.outputPath('project-supplement-en.png'),animations:'disabled'})
  await helper.getByLabel('Package source').selectOption({label:'Offline'})
  await expect(helper).toContainText('Place ckpt-v1.0.0.zip')
  await expect(helper.getByLabel('CrystalFlow project folder')).toHaveValue(project)
  await helper.locator('[data-test=install-plan]').press('Enter')
  await expect(helper.locator('pre.code')).toContainText('unzip -p')
  await expect(helper.locator('pre.code')).not.toContainText(/git clone|uv pip|curl /)
  await helper.getByText('Edit installation options').press('Enter')
  await helper.getByLabel('Verify existing files only').check()
  await helper.locator('[data-test=install-plan]').press('Enter')
  await expect(helper.locator('pre.code')).toContainText('sha256sum')
  await expect(helper.locator('pre.code')).not.toContainText(/unzip|curl |mkdir|ln -T|uv /)
  expect(await helper.locator('.el-dialog').evaluate(el=>el.scrollWidth-el.clientWidth)).toBeLessThanOrEqual(1)
  await page.keyboard.press('Escape')
  await expect(helper).toHaveCount(0)
  await expect(form.getByLabel('CrystalFlow project folder')).toHaveValue(project)
  expect(posts).toEqual([])
})

test('supplementing software uses the discovered environment and a new install returns the edited paths', async ({page,launch}) => {
  const requests: Record<string,string>[] = []
  const existing = '~/lab/installed'
  await page.route('**/registrations/discover', async route => {
    const body = route.request().postDataJSON()
    requests.push(body)
    const report = detection('mattergen',body.source_root)
    const id = 'mp_20_base'
    Object.assign(report.models.find(m => m.model_id === id)!, {status:'missing',reason:id})
    delete report.model_dirs[id]
    report.paths.environment = body.environment || existing
    report.paths.environment_file = report.paths.environment + '/inventory.json'
    await route.fulfill({json:report})
  })
  await page.route('**/registrations/preview', async route => {
    const {entry} = route.request().postDataJSON()
    await route.fulfill({json:{entry,preview:'review',models:detection('mattergen',mg).models}})
  })
  const posts = await openSetup(page,launch,'MatterGen')
  await page.getByRole('button',{name:'查看安装步骤',exact:true}).press('Enter')
  const helper = page.getByRole('dialog',{name:/安装助手/})
  await helper.locator('[data-test=install-supplement]').click()
  await expect(helper.locator('[data-test=model-checklist]')).toContainText('8 / 9')
  await helper.locator('[data-test=install-plan]').click()
  await expect(helper.locator('pre.code')).not.toContainText(/uv venv|uv pip|git clone/)
  await helper.locator('[data-test=confirm-install-step]').click()
  await helper.getByText('带入路径并配置 MatterGen').click()
  const dialog = page.getByRole('dialog',{name:'配置结构生成器'})
  await expect(dialog.getByLabel('Python 环境目录')).toHaveValue(existing)
  await expect(dialog.getByRole('button',{name:'保存配置'})).toBeEnabled()
  expect(requests.at(-1)?.environment).toBe(existing)
  await dialog.getByRole('button',{name:'获取模型',exact:true}).click()
  await helper.locator('[data-test=install-new]').click()
  await helper.getByLabel('MatterGen 环境目录').fill('~/lab/next')
  await helper.getByLabel('MatterGen 项目目录').fill('~/packages/next')
  await helper.locator('[data-test=install-plan]').click()
  for (let i=0; i<7; i++) await helper.locator('[data-test=confirm-install-step]').click()
  await helper.getByText('带入路径并配置 MatterGen').click()
  await expect(dialog.getByRole('button',{name:'保存配置'})).toBeEnabled()
  expect(requests.at(-1)).toEqual({kind:'mattergen',source_root:'~/packages/next',environment:'~/lab/next'})
  expect(posts).toEqual([])
})
