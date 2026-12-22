import type { Page } from '@playwright/test'
import { test, expect } from './localAgent'
import { chooseMethod, openDrawer, closeDrawer } from './editor'

test.skip(process.platform !== 'linux' || process.env.MATCSG_STORAGE_GUI !== '1', 'Uses the local Core method catalog')

const methods = [
  ['airss.formula', '通用随机搜索', '盐类随机搜索'],
  ['pyxtal.formula', '按对称位点生成', '岩盐结构'],
  ['tcsp.formula', '原型替换', '钙钛矿替换'],
  ['mattergen.chemical_system', '限定元素集合', '锂氧体系'],
  ['crystalflow.formula', '固定晶胞组成', '固定八原子晶胞'],
  ['mattergen.unconditional', '扩散生成', '扩散采样'],
  ['crystalflow.unconditional', '流模型生成', '流模型采样'],
  ['mattergen.property', '按材料性质生成 · MatterGen', '带隙'],
  ['crystalflow.property', '按材料性质生成 · CrystalFlow', '高压晶胞'],
]

const choice = (page: Page, key: string) => page.locator('[data-test="method-' + key + '"]')
const parameter = (page: Page, key: string) => page.locator('[data-test="param-' + key + '"]')
const next = (page: Page) => page.locator('[data-test=next]')

async function begin(page: Page, launch: string) {
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await expect(page.locator('.toolbar .environment')).toHaveText('Linux', {timeout:30_000})
  await start(page)
}

test('older agents still allow drafts but cannot silently flatten new independent tasks', async ({page,launch}) => {
  await page.route('**/environments/local/check', async route => {
    const response = await route.fetch()
    const caps = await response.json()
    caps.features = caps.features.filter((name:string) => name !== 'composition_layout')
    await route.fulfill({response,json:caps})
  })
  await begin(page,launch)
  const warning = page.locator('[data-test=layout-upgrade]')
  await expect(warning).toHaveCount(0)
  await chooseMethod(page, 'crystalflow.unconditional')
  await expect(warning).toContainText('升级计算端')
  await expect(page.getByRole('button',{name:'保存草稿'})).toBeEnabled()
  await chooseMethod(page, 'airss.formula')
  await expect(warning).toHaveCount(0)
})

async function start(page: Page) {
  await page.locator('#sidebar [data-nav=new]').click()
  await page.locator('[data-test=name]').fill('晶体结构搜索')
  await expect(page.locator('.steps, .method-tree')).toHaveCount(0)
  await expect(page.locator('[data-test=method-picker]')).toBeEnabled()
  await expect(page.locator('.editor-option')).toHaveCount(4)
  await expect(page.locator('.generator-name')).toHaveText('AIRSS')
}

async function saveTemplate(page: Page, name: string) {
  await page.getByRole('button', {name:'保存为模板'}).click()
  const dialog = page.locator('.el-dialog:visible')
  await dialog.getByRole('textbox').fill(name)
  const saving = page.waitForResponse(/templates$/)
  await dialog.getByRole('button', {name:'保存',exact:true}).click()
  const response = await saving
  expect(response.ok(), await response.text()).toBeTruthy()
  await expect(dialog).toBeHidden()
  return (await response.json())[name]
}

test('nine methods save only the active form and reopen in a validated copy', async ({page,launch},info) => {
  test.setTimeout(150_000)
  const submissions: string[] = []
  const errors: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  page.on('request', r => {
    if (r.method() === 'POST' && /\/(probe|experiments)$/.test(r.url())) submissions.push(r.url())
  })
  // Use actual descriptors and the local client store. Supply disposable registrations and previews.
  await page.route('**/environments/local/generators', async route => {
    const raw = await route.fetch()
    const catalog = await raw.json()
    for (const [i,[key]] of methods.entries()) {
      if (i < 2) continue
      const [generator,mode] = key.split('.')
      const model_id = [null,null,null,'chemical_system','CSP-mp-20','mattergen_base','DNG-mp-20','dft_band_gap','CSP-mp-calypso-60'][i]
      catalog.profiles.push({name:'resource-'+i,generator,mode,kind:'formula',available:true,model_id,
        parameters:i===2?{target_space_group:221}:{},tasks:[],runtime:{device:i>2?'cuda':'cpu'}})
    }
    await route.fulfill({json:catalog})
  })
  await page.route('**/environments/local/diagnostics', r => r.fulfill({json:{checks:[]}}))
  await page.route('**/experiments/validate', route => {
    const data = route.request().postDataJSON()
    const settings = data.settings
    const systems = settings.formulas || settings.generation.tasks.map((row: {task_id:string})=>row.task_id)
    const generator = settings.generation?.name ?? 'airss'
    const gpu = generator==='mattergen'||generator==='crystalflow'
    return route.fulfill({json:{id:data.id,systems,normalized:systems,generator,preview:'verified',
      attempts:systems.length * settings.options.num_structures,resources:{threads:1,uses_cuda:gpu,
        generation_device:gpu?'cuda':'cpu',generation_threads:1,concurrent:1,cpus_per_task:1}}})
  })
  await begin(page, launch)
  await page.locator('[data-test=method-picker]').click()
  await expect(page.locator('.method-group-title')).toHaveCount(4)
  await expect(page.locator('.method-tree .method-link')).toHaveCount(10)
  await expect(page.locator('.method-tree')).toContainText('CrystalFlow · 按材料性质生成')
  await expect(page.locator('.method-link.chosen')).toHaveCount(1)
  const saved = []
  for (const [i,[key,title,template]] of methods.entries()) {
    await chooseMethod(page, key)
    await expect(page.locator('[data-test=method-name]')).toHaveText(title.split(' · ')[0])
    if (key.endsWith('.property')) await expect(page.locator('.generator-name')).toHaveText(title.split(' · ')[1])
    await expect(page.locator('[data-test=method-picker]')).toHaveAttribute('aria-expanded','false')
    if (i>=2) await page.locator('[data-test=profile]').selectOption('resource-'+i)
    await openDrawer(page, 'generation')
    if (i===0) await page.locator('[data-test=formulas]').fill('NaCl')
    if (i===1) {
      await expect(page.locator('[data-test=formulas]')).toHaveValue('NaCl')
      await expect(page.locator('.cell-preview')).toContainText('Na4Cl4 · 8 个原子')
      await expect(page.locator('.cell-input')).toContainText('NaCl × 4')
      await expect(page.locator('.required-note')).toHaveText('必填')
      await expect(page.locator('#unit-symprec')).toHaveText('Å')
      await expect(page.locator('#unit-angle_tolerance')).toHaveText('°')
    }
    if (i===2) {
      await page.locator('[data-test=formulas]').fill('SrTiO3')
      await page.locator('.parameter-more summary').click()
      await parameter(page,'target_space_group').fill('')
      await parameter(page,'allow_oxidation_fallback').uncheck()
    }
    if (i>=3) await expect(page.locator('[data-test=formulas]')).toHaveCount(0)
    if (i===3) {
      await page.locator('[data-test=task-input]').fill('Li O')
      await parameter(page,'diffusion_guidance_factor').fill('3.5')
    }
    if (i===4) {
      await expect(page.locator('[data-test=task-input]')).toHaveValue('')
      await page.locator('[data-test=task-input]').fill('Na4Cl4')
      await parameter(page,'ode_steps').fill('70')
      await expect(parameter(page,'anneal_coords')).toBeChecked()
    }
    if (i>=5) await expect(page.locator('[data-test=task-input]')).toHaveCount(0)
    if (i===5) {
      await expect(parameter(page,'diffusion_guidance_factor')).toHaveCount(0)
      await page.locator('.parameter-more summary').click()
      await parameter(page,'position_snr').fill('0.6')
    }
    if (i===6) {
      await expect(parameter(page,'anneal_coords')).not.toBeChecked()
      await expect(parameter(page,'ode_steps')).toHaveValue('100')
      await parameter(page,'ode_steps').fill('120')
    }
    if (i===7) await page.locator('[data-test=target-dft_band_gap]').fill('2')
    if (i===8) {
      await page.locator('[data-test=target-formula]').fill('Si3O6')
      await page.locator('[data-test=target-pressure]').fill('10')
    }
    await page.locator('[data-test=attempts]').fill(String(i+10))
    const value = await saveTemplate(page, template)
    expect(value).not.toHaveProperty('pinned')
    expect(value).not.toHaveProperty('flowVersion')
    if (i===0) expect(value).not.toHaveProperty('generation')
    else {
      expect(value).not.toHaveProperty('seed')
      expect(value.generation.name+'.'+value.generation.mode).toBe(key)
      if (i===2) expect(value.generation.parameters).toMatchObject({target_space_group:null,allow_oxidation_fallback:false})
      if (i>=3) expect(value).not.toHaveProperty('formulas')
      if (i===5 || i===6) expect(value.generation.tasks[0].conditions).toEqual({})
      if (i===7) expect(value.generation.tasks[0].conditions).toEqual({dft_band_gap:2})
      if (i===8) expect(value.generation.tasks[0].conditions).toEqual({formula:'Si3O6',pressure:10})
    }
    saved.push(value)
  }
  await chooseMethod(page, 'mattergen.chemical_system')
  await expect(parameter(page,'diffusion_guidance_factor')).toHaveValue('3.5')
  await expect(page.locator('[data-test=task-input]')).toHaveValue('Li O')
  await expect(page.locator('[data-test=attempts]')).toHaveValue('13')
  async function library() {
    await page.locator('#sidebar [data-nav=templates]').click()
  }
  await library()
  await page.locator('[data-test=discard]').click()
  await expect(page.locator('.template-entry')).toHaveCount(9)
  await page.getByRole('searchbox').fill('pyxtal')
  await expect(page.locator('.template-entry')).toHaveCount(1)
  await page.getByRole('searchbox').fill('')
  await page.locator('.template-entry').filter({hasText:'岩盐结构'}).locator('summary').first().click()
  await expect(page.locator('.el-message')).toHaveCount(0)
  await expect(page.locator('.template-entry details[open] h3').first()).toBeVisible()
  await page.screenshot({path:info.outputPath('templates-zh.png'),fullPage:true})
  for (const [i,[key,title]] of methods.entries()) {
    await chooseMethod(page, key)
    await expect(page.locator('.template-entry')).toHaveCount(1)
    await page.getByRole('button',{name:'使用副本'}).click()
    await expect(page.locator('[data-test=method-name]')).toHaveText(title.split(' · ')[0])
    await expect(page.locator('[data-test=attempts]')).toHaveValue(String(i+10))
    const request = page.waitForRequest(/experiments\/validate$/)
    await next(page).click()
    const sent = (await request).postDataJSON().settings
    expect(sent.check_environment).toBe(true)
    delete sent.check_environment
    expect({...sent,name:saved[i].name}).toEqual(saved[i])
    await expect(page.locator('[data-test=review] h1')).toHaveText('核对计算配置')
    await expect(page.locator('.summary')).toContainText(title)
    await library()
  }
  expect(submissions).toEqual([])
  expect(errors).toEqual([])
})

test('pin layout survives reload and invalid advanced values are revealed', async ({page,launch},info) => {
  await begin(page, launch)
  await page.locator('[data-test=method-picker]').press('Enter')
  await expect(choice(page,'pyxtal.formula')).toBeVisible()
  await choice(page,'pyxtal.formula').press('Enter')
  await page.locator('[data-test=formulas]').fill('NaCl')
  await openDrawer(page, 'generation')
  const more = page.locator('.parameter-more')
  await more.locator('summary').click()
  const pin = page.locator('[data-pin=factor]')
  await parameter(page,'factor').fill('1.25')
  await pin.click()
  await expect(pin).toHaveAttribute('aria-pressed','true')
  await parameter(page,'symprec').fill('0')
  await more.locator('summary').click()
  await expect(more.locator('summary')).toContainText('已修改 1')
  await closeDrawer(page)
  await next(page).click()
  await expect(parameter(page,'symprec')).toBeVisible()
  await expect(parameter(page,'symprec')).toBeFocused()
  await parameter(page,'symprec').fill('0.02')
  await chooseMethod(page, 'airss.formula')
  await more.locator('summary').click()
  const seedPin = page.locator('[data-pin=raw-seed]')
  await seedPin.click()
  await expect(seedPin).toHaveAttribute('aria-pressed','true')
  await chooseMethod(page, 'pyxtal.formula')
  await expect(parameter(page,'factor')).toHaveValue('1.25')
  await expect(parameter(page,'factor')).toBeVisible()
  await page.reload()
  await expect(page.locator('.toolbar .environment')).toHaveText('Linux')
  await start(page)
  await openDrawer(page, 'generation')
  await expect(seedPin).toHaveAttribute('aria-pressed','true')
  await expect(page.locator('#control-raw-seed')).toBeVisible()
  await chooseMethod(page, 'pyxtal.formula')
  await expect(pin).toHaveAttribute('aria-pressed','true')
  await page.locator('[data-test=formulas]').fill('NaCl')
  await expect(parameter(page,'factor')).toHaveValue('1.1')
  await parameter(page,'factor').fill('1.2')
  await page.getByText('恢复默认布局').click()
  await expect(pin).toHaveAttribute('aria-pressed','false')
  await expect(parameter(page,'factor')).toHaveValue('1.2')
  await page.getByText('恢复参数默认值').click()
  await expect(parameter(page,'factor')).toHaveValue('1.1')
  await page.locator('.toolbar .language').click()
  await expect(page.locator('.method-ready')).toBeVisible()
  await page.screenshot({path:info.outputPath('symmetry-en.png'),fullPage:true})
  await closeDrawer(page)
  await page.setViewportSize({width:390,height:844})
  await page.locator('.toolbar .theme-toggle').click()
  const picker = page.locator('[data-test=method-picker]')
  await expect(picker).toBeVisible()
  await picker.press('Enter')
  await expect(choice(page,'mattergen.unconditional')).toBeVisible()
  await chooseMethod(page, 'crystalflow.formula')
  await expect(picker).toHaveAttribute('aria-expanded','false')
  await expect(page.locator('[data-test=task-input]')).toHaveValue('')
  await expect(page.getByLabel('Model profile')).toHaveValue('')
  await expect(page.locator('.generation-body')).toContainText('Configure the generator and check its weights in Environments. CSP-mp-20')
  await expect(page.getByRole('button',{name:'Configure this model'})).toBeVisible()
  await page.locator('[data-test=task-input]').fill('Na4Cl4')
  await expect(page.locator('.method-status')).toContainText('Needs attention')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  await page.screenshot({path:info.outputPath('narrow-dark.png'),fullPage:true})
  const saving = page.waitForResponse(r=>r.url().endsWith('/draft') && r.request().method()==='POST')
  await page.getByRole('button',{name:'Save draft'}).click()
  const response = await saving
  expect(response.ok()).toBeTruthy()
  const draft = response.request().postDataJSON()
  expect(draft.flowVersion).toBe(2)
  expect(draft.step).toBe(1)
  expect(draft.settings.generation.tasks[0].conditions.formula).toBe('Na4Cl4')
  await next(page).click()
  await expect(page.locator('[data-test=profile]')).toBeFocused()
})

test('seed directives, raw text and partial templates respect the active composition', async ({page,launch},info) => {
  await begin(page, launch)
  const formulas = page.locator('[data-test=formulas]')
  const count = page.locator('[data-test=attempts]')
  await formulas.fill('NaCl\nKCl')
  await count.fill('0')
  await page.getByRole('button',{name:'保存为模板'}).click()
  await expect(count).toBeFocused()
  await expect(page.locator('.el-dialog:visible')).toHaveCount(0)
  await count.fill('1000')
  const ops = page.locator('#control-SYMMOPS')
  const number = page.locator('#control-SYMMNO')
  await openDrawer(page, 'generation')
  await page.locator('.parameter-more > summary').click()
  await expect(ops).toHaveValue('1-4')
  page.once('dialog', d => d.dismiss())
  await number.fill('225')
  await expect(ops).toHaveValue('1-4')
  await expect(number).toHaveValue('')
  page.once('dialog', d => d.accept())
  await number.fill('225')
  await expect(ops).toHaveValue('')
  await page.getByLabel('MINSEP',{exact:true}).fill('1.8')
  await expect(page.locator('[data-test=shared-airss-values]')).toContainText('MINSEP')
  await expect(page.locator('.method-totals')).toContainText('2,000')
  await expect(page.locator('.method-ready')).toBeVisible()
  await page.locator('#drawer-title').click()
  await page.screenshot({path:info.outputPath('generation-zh.png'),fullPage:true})
  await formulas.fill('NaCl')
  await count.fill('12')
  await expect(page.locator('[data-test=shared-airss-values]')).toHaveCount(0)
  await page.locator('#control-SYSTEM').selectOption('Cubi')
  await page.getByRole('button',{name:'添加元素对'}).click()
  await page.getByLabel('元素一 1').fill('Na')
  await page.getByLabel('元素二 1').fill('Cl')
  await page.getByLabel('间距 1').fill('2.4')
  await page.locator('[data-test=raw-toggle]').click()
  const raw = page.locator('#control-raw-seed')
  await expect(raw).toHaveValue(/#MINSEP=1.8 Na-Cl=2.4/)
  const original = await raw.inputValue()
  expect(original).toContain('#SYMMNO=225')
  expect(original).not.toContain('#SYMMOPS')
  expect(original).toContain('#SYSTEM=Cubi')
  await raw.fill(original + '\n#FORMULA=NaCl\n#CUSTOM=retained-in-source\n')
  const saved = await saveTemplate(page,'岩盐间距')
  expect(saved.seed).toContain('#CUSTOM=retained-in-source')
  await formulas.fill('KCl')
  await count.fill('5')
  await raw.fill('#NFORM=1\n#SYMMOPS=1\n#MINSEP=1.4\n#CUSTOM=keep\n')
  await expect(ops).toHaveValue('1')
  await expect(page.locator('.pair-edit')).toHaveCount(0)
  await page.locator('[data-test=apply-template]').click()
  const dialog = page.locator('.el-dialog:visible')
  await expect(dialog).toContainText('元素对与当前体系不匹配')
  await expect(dialog).toContainText('模板原体系 · NaCl')
  await expect(dialog).toContainText('复杂指令')
  await expect(dialog.locator('.template-changes')).toContainText('225')
  await expect(count).toHaveValue('5')
  await dialog.getByRole('button',{name:'取消'}).click()
  await expect(raw).toHaveValue(/#NFORM=1\n#SYMMOPS=1/)
  await page.locator('[data-test=apply-template]').click()
  await dialog.getByRole('button',{name:'应用生成参数'}).click()
  await expect(formulas).toHaveValue('KCl')
  await expect(count).toHaveValue('12')
  await expect(number).toHaveValue('225')
  const partial = await raw.inputValue()
  expect(partial).toContain('#CUSTOM=keep')
  expect(partial).toContain('#SYMMNO=225')
  expect(partial).toContain('#MINSEP=1.4')
  expect(partial).not.toMatch(/Na|retained-in-source|#SYMMOPS/)
  await chooseMethod(page, 'pyxtal.formula')
  await expect(formulas).toHaveValue('KCl')
  await expect(page.locator('[data-test=apply-template]')).toBeDisabled()
  await chooseMethod(page, 'airss.formula')
  await expect(raw).toHaveValue(partial)
})

test('an unfinished seed survives switches and local draft recovery without entering the submitted settings', async ({page,launch}) => {
  await begin(page,launch)
  await page.locator('[data-test=formulas]').fill('NaCl')
  await openDrawer(page, 'generation')
  await page.locator('.parameter-more > summary').click()
  await page.locator('[data-test=raw-toggle]').click()
  const raw = page.locator('#control-raw-seed')
  await raw.fill('#NFORM=3\n#CUSTOM=xyz\n#MINSEP=1.4\n')
  await page.getByRole('button',{name:'添加元素对'}).click()
  await page.getByLabel('元素一 1').fill('Na')
  await chooseMethod(page, 'pyxtal.formula')
  await expect(page.locator('.generator-name')).toHaveText('PyXtal')
  await chooseMethod(page, 'airss.formula')
  await expect(page.getByLabel('元素一 1')).toHaveValue('Na')
  const saving = page.waitForResponse(r=>r.url().endsWith('/draft') && r.request().method()==='POST')
  await page.getByRole('button',{name:'前往配置'}).click()
  const response = await saving
  const draft = response.request().postDataJSON()
  expect(draft.seedDraft.pairs[0].first).toBe('Na')
  expect(draft.settings).not.toHaveProperty('seedDraft')
  expect(draft.settings.seed).not.toContain('Na-')
  await page.getByText(/返回实验草稿/).click()
  await next(page).click()
  await expect(page.getByLabel('元素一 1')).toBeVisible()
  await expect(page.getByLabel('元素一 1')).toHaveValue('Na')
  await page.getByLabel('元素二 1').fill('Cl')
  await page.getByLabel('间距 1').fill('2.3')
  await expect(raw).toHaveValue(/Na-Cl=2.3/)
  await page.getByText('恢复参数默认值').click()
  await expect(raw).toHaveValue(/#CUSTOM=xyz/)
  await expect(raw).not.toHaveValue(/Na-Cl|#MINSEP/)
})

test('legacy resource drafts recheck the active environment and never restore a submission token', async ({page,launch}) => {
  await begin(page, launch)
  await page.locator('[data-test=formulas]').fill('NaCl')
  await chooseMethod(page, 'pyxtal.formula')
  await openDrawer(page, 'generation')
  await parameter(page,'formula_units').fill('4')
  await openDrawer(page, 'resources')
  const saving = page.waitForResponse(r=>r.url().endsWith('/draft') && r.request().method()==='POST')
  await page.getByRole('button',{name:'保存草稿'}).click()
  const old = (await saving).request().postDataJSON()
  delete old.flowVersion
  old.step = 3
  await page.route('**/environments/local/draft', r=>r.fulfill({json:old}))
  await page.locator('nav').getByRole('button',{name:'计算环境'}).click()
  await page.getByRole('tab',{name:'结构搜索'}).click()
  const checking = page.waitForRequest(r=>r.url().endsWith('/diagnostics') && r.postDataJSON().target.generator==='pyxtal')
  await page.getByText(/返回实验草稿/).click()
  await checking
  await expect(page.locator('[data-drawer=resources]')).toBeVisible()
  await expect(next(page)).toHaveText('检查并预览')
  await expect(page.locator('[data-test=method-picker]')).toContainText('按对称位点生成')
  await openDrawer(page, 'generation')
  await expect(parameter(page,'space_group')).toHaveValue('225')
})

test('a partial model template keeps the task, profile and resource settings of the destination', async ({page,launch}) => {
  await page.route('**/environments/local/generators',async route=>{
    const catalog = await (await route.fetch()).json()
    for (const name of ['source','destination']) {
      catalog.profiles.push({name,generator:'crystalflow',mode:'formula',model_id:'CSP-mp-20',kind:'task',available:true,
        parameters:{}, tasks:[], runtime:{device:'cuda'}})
    }
    await route.fulfill({json:catalog})
  })
  await begin(page,launch)
  await chooseMethod(page, 'crystalflow.formula')
  const profile = page.locator('[data-test=profile]')
  const condition = page.locator('[data-test=task-input]')
  const count = page.locator('[data-test=attempts]')
  const id = page.locator('[data-test=task-id]')
  await profile.selectOption('source')
  await id.fill('nacl')
  await condition.fill('Na4Cl4')
  await count.fill('25')
  await openDrawer(page, 'generation')
  await parameter(page,'ode_steps').fill('70')
  await saveTemplate(page,'固定晶胞')
  await profile.selectOption('destination')
  await id.fill('kcl')
  await condition.fill('K4Cl4')
  await count.fill('7')
  await openDrawer(page, 'resources')
  await page.locator('.resource-controls-form summary').click()
  await page.locator('[data-test=chunk]').fill('2')
  await openDrawer(page, 'generation')
  await page.locator('[data-test=apply-template]').click()
  const dialog = page.locator('.el-dialog:visible')
  await expect(dialog.locator('.template-changes')).toContainText('ode_steps')
  await expect(parameter(page,'ode_steps')).toHaveValue('100')
  await dialog.getByRole('button',{name:'应用生成参数'}).click()
  await expect(dialog).toBeHidden()
  await expect(profile).toHaveValue('destination')
  await expect(condition).toHaveValue('K4Cl4')
  await expect(id).toHaveValue('kcl')
  await expect(count).toHaveValue('25')
  await expect(parameter(page,'ode_steps')).toHaveValue('70')
  const copy = await saveTemplate(page,'目标体系')
  expect(copy.profile).toBe('destination')
  expect(copy.options.chunk_size).toBe(2)
  expect(copy.generation.tasks[0]).toMatchObject({task_id:'kcl',conditions:{formula:'K4Cl4'}})
})

test('failed catalog can be retried with the input intact and replay has no generator parameters', async ({page,launch}) => {
  await page.route('**/environments/local/generators',route=>route.fulfill({status:503,json:{detail:'Unavailable'}}),{times:1})
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await page.locator('#sidebar [data-nav=new]').click()
  await page.locator('[data-test=name]').fill('重试')
  await page.locator('[data-test=formulas]').fill('KCl')
  await expect(next(page)).toBeDisabled()
  await page.getByRole('button',{name:'重新加载算法目录'}).click()
  await expect(next(page)).toBeEnabled()
  await chooseMethod(page, 'replay')
  await expect(page.locator('.parameter-groups')).toHaveCount(0)
  await expect(page.locator('[data-test=apply-template]')).toHaveCount(0)
  await expect(page.getByRole('button',{name:'保存为模板'})).toBeDisabled()
  await next(page).click()
  await expect(page.locator('[data-test=replay]')).toBeFocused()
  await chooseMethod(page, 'pyxtal.formula')
  await expect(page.locator('[data-test=formulas]')).toHaveValue('KCl')
  await page.getByLabel('使用独立任务编号').check()
  await expect(page.locator('[data-test=task-input]')).toHaveValue('KCl')
})

test('changing between formula and task views keeps edited inputs and explicit identifiers', async ({page,launch}) => {
  await begin(page,launch)
  await chooseMethod(page, 'pyxtal.formula')
  const formulas = page.locator('[data-test=formulas]')
  const explicit = page.getByLabel('使用独立任务编号')
  await formulas.fill('NaCl')
  await explicit.check()
  await page.locator('[data-test=task-id]').fill('salt')
  await explicit.uncheck()
  await formulas.fill('KCl\nLiCl')
  await explicit.check()
  await expect(page.locator('[data-test=task-input]')).toHaveCount(2)
  await expect(page.locator('[data-test=task-id]').first()).toHaveValue('salt')
  await expect(page.locator('[data-test=task-input]').first()).toHaveValue('KCl')
  await expect(page.locator('[data-test=task-input]').last()).toHaveValue('LiCl')
  await chooseMethod(page, 'mattergen.chemical_system')
  await expect(page.locator('[data-test=task-input]')).toHaveValue('')
  await chooseMethod(page, 'pyxtal.formula')
  await expect(page.locator('[data-test=task-input]').last()).toHaveValue('LiCl')
})

test('a mixed-mode historical template requires a method before its conditions can change', async ({page,launch}) => {
  await page.route('**/api/v1/environments', async route => {
    const data = await (await route.fetch()).json()
    data.templates = {mixed:{
      name:'mixed', workers:1, options:{num_structures:2,chunk_size:1}, relaxation:{},
      generation:{name:'mattergen',mode:'chemical_system',parameters:{},tasks:[
        {task_id:'a',generation_mode:'chemical_system',conditions:{elements:['Li','O']}},
        {task_id:'b',generation_mode:'unconditional',conditions:{}},
      ]},
    }}
    await route.fulfill({json:data})
  })
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await expect(page.locator('.toolbar .environment')).toHaveText('Linux')
  await page.locator('#sidebar [data-nav=templates]').click()
  await chooseMethod(page, 'unknown')
  await page.getByRole('button',{name:'使用副本'}).click()
  await expect(page.locator('[data-test=method-name]')).toHaveText('待确认方法')
  await expect(page.locator('.generator-name')).toHaveCount(0)
  await expect(page.getByRole('button',{name:'保存为模板'})).toBeDisabled()
  await expect(next(page)).toBeDisabled()
  await chooseMethod(page, 'mattergen.chemical_system')
  await expect(page.locator('[data-test=task-input]')).toHaveCount(1)
  await expect(page.locator('[data-test=task-input]')).toHaveValue('')
})

test('older catalogs expose only their existing controls and validate a compatible form', async ({page,launch}) => {
  await page.route('**/environments/local/generators', async route => {
    const data = await (await route.fetch()).json()
    for (const descriptor of Object.values(data.generators) as {fields?:unknown}[]) delete descriptor.fields
    await route.fulfill({json:data})
  })
  await begin(page,launch)
  await page.locator('[data-test=formulas]').fill('NaCl')
  await expect(page.locator('#control-SYMMNO, #control-PACKING, #control-AUTOSLACK')).toHaveCount(0)
  await expect(page.locator('#control-SYSTEM')).toHaveCount(0)
  await expect(page.locator('#control-element_pairs')).toHaveCount(0)
  await chooseMethod(page, 'pyxtal.formula')
  await expect(parameter(page,'factor')).toHaveCount(0)
  await expect(parameter(page,'symprec')).toHaveCount(0)
  await expect(parameter(page,'space_group')).toHaveValue('225')
  const response = page.waitForResponse(/experiments\/validate$/)
  await next(page).click()
  const result = await response
  expect(result.ok(), await result.text()).toBe(true)
  expect(result.request().postDataJSON().settings.generation.parameters).toEqual({
    space_group:225, formula_units:4, seed:2718, max_count:10,
  })
  await expect(page.locator('[data-test=review] h1')).toHaveText('核对计算配置')
})

test('agents without a form catalog keep the original seed protocol through preflight', async ({page,launch}) => {
  const requests: string[] = []
  page.on('request', req => {
    if (/\/environments\/local\/(generators|diagnostics|probe)$/.test(req.url())
      || req.method()==='POST' && req.url().endsWith('/experiments')) requests.push(req.url())
  })
  await page.route('**/environments/local/check', async route => {
    const caps = await (await route.fetch()).json()
    caps.features = caps.features.filter((feature: string) => feature !== 'generator_forms')
    await route.fulfill({json:caps})
  })
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await page.locator('#sidebar [data-nav=new]').click()
  await page.locator('[data-test=name]').fill('旧计算端')
  await expect(page.getByLabel('输入类型')).toBeVisible()
  await expect(page.locator('.method-menu')).toHaveCount(0)
  await expect(page.locator('#control-SYMMNO, #control-PACKING, #control-AUTOSLACK')).toHaveCount(0)
  await page.locator('[data-test=formulas]').fill('Si')
  await openDrawer(page, 'generation')
  await page.locator('#control-NFORM').fill('2')
  const response = page.waitForResponse(/experiments\/validate$/)
  await next(page).click()
  const result = await response
  expect(result.ok(), await result.text()).toBe(true)
  const {settings} = result.request().postDataJSON()
  expect(settings).not.toHaveProperty('generation')
  expect(settings).not.toHaveProperty('check_environment')
  expect((await result.json()).seed).toContain('#NFORM=2')
  await expect(page.locator('[data-test=review] h1')).toHaveText('核对计算配置')
  expect(requests).toEqual([])
})

const layouts = [
  [['NFORM','SYMMOPS','MINSEP','VARVOL'], ['PACKING','SLACK','AUTOSLACK','CONS','ACONS','COMPACT','SYSTEM','SYMMNO','BREAKAMP']],
  [['space_group','formula_units'], ['seed','max_count','factor','t_factor','symprec','angle_tolerance','use_asu']],
  [['topn'], ['target_space_group','allow_oxidation_fallback','save_metadata']],
  [['diffusion_guidance_factor'], ['seed','sampling_batch_size','n_steps_corrector','position_snr','cell_snr','position_max_step_size','cell_max_step_size','record_trajectories']],
  [['ode_steps'], ['seed','sampling_batch_size','anneal_coords','anneal_lattice','anneal_slope','anneal_offset','step_lr','record_trajectories']],
  [[], ['seed','sampling_batch_size','n_steps_corrector','position_snr','cell_snr','position_max_step_size','cell_max_step_size','record_trajectories']],
  [['ode_steps'], ['seed','sampling_batch_size','anneal_coords','anneal_lattice','anneal_slope','anneal_offset','step_lr','dataset','anneal_type','record_trajectories']],
  [['diffusion_guidance_factor'],['seed','sampling_batch_size','n_steps_corrector','position_snr','cell_snr','position_max_step_size','cell_max_step_size','record_trajectories']],
  [['guide_factor','ode_steps'],['step_lr','seed','sampling_batch_size','anneal_coords','anneal_lattice','anneal_slope','anneal_offset','record_trajectories']],
]

test('nine independent parameter grids fit desktop, tablet and phone in both languages and themes', async ({page,launch},info) => {
  test.setTimeout(130_000)
  await begin(page,launch)
  const section = page.locator('.parameter-groups')
  const advanced = section.locator('.parameter-more')
  for (const [i,[key]] of methods.entries()) {
    await chooseMethod(page, key)
    await openDrawer(page, 'generation')
    await advanced.locator('summary').click()
    const [common,more] = layouts[i]
    if (key==='airss.formula') await page.locator('[data-test=formulas]').fill('NaCl Si')
    for (const [language,theme] of [['zh','light'],['zh','dark'],['en','dark'],['en','light']]) {
      if (language==='en' && theme==='dark') await page.locator('.toolbar .language').click()
      else if (language!== 'zh' || theme!=='light') await page.locator('.toolbar .theme-toggle').click()
      await expect(section.locator('.parameter-field:not(.wide-field) .field-title label')).toHaveText([...common,...more])
      await expect(advanced.locator('.parameter-field:not(.wide-field) .field-title label')).toHaveText(more)
      const hints = await section.locator('.parameter-help').allTextContents()
      expect(hints.length).toEqual(common.length+more.length)
      expect(hints.every(text=>!!text.trim() && /[\u4e00-\u9fa5]/.test(text)===(language==='zh'))).toBeTruthy()
      for (const width of [1440,1366,1280,960,680,390]) {
        await page.setViewportSize({width,height:960})
        const layout = await section.evaluate(root => {
          const grid = root.querySelector('.parameter-more .parameter-grid')!
          const common = root.querySelector(':scope > div:not(.parameter-editors) > .parameter-grid')
          const bad = [...root.querySelectorAll('.parameter-grid,.parameter-box,.parameter-help,.field-title,.parameter-value')]
            .filter(el=>el.scrollWidth>el.clientWidth+1 || el.scrollHeight>el.clientHeight+1)
          const measure = document.createElement('canvas').getContext('2d')!
          for (const input of root.querySelectorAll<HTMLInputElement>('.parameter-value input:placeholder-shown')) {
            measure.font = getComputedStyle(input,'::placeholder').font
            if (measure.measureText(input.placeholder).width > input.clientWidth+1) bad.push(input)
          }
          return {
            common:common ? getComputedStyle(common).gridTemplateColumns.split(' ').length : 0,
            more:getComputedStyle(grid).gridTemplateColumns.split(' ').length,
            overflow:bad.map(el=>el.id || el.textContent),
            page:document.documentElement.scrollWidth,
          }
        })
        const columns = width === 680 || (key === 'pyxtal.formula' && width > 700) ? 2 : 1
        expect(layout,key+' '+language+' '+theme+' '+width).toEqual({
          common: Math.min(columns, common.length),
          more: columns, overflow:[], page:width,
        })
        if ((width===1440 || (width===390 && i===0)) && ((language==='en')===(theme==='dark'))) {
          await page.locator('#parameter-drawer').screenshot({path:info.outputPath(key+'-'+language+'-'+width+'.png')})
        }
      }
      await page.setViewportSize({width:1440,height:960})
    }
    await page.locator('.toolbar .language').click()
  }
})

test('optional AIRSS controls round-trip without materializing estimates or conflicting directives', async ({page,launch}) => {
  await begin(page,launch)
  await page.locator('[data-test=formulas]').fill('Si\nNaCl')
  await openDrawer(page, 'generation')
  await page.locator('[data-test=raw-toggle]').click()
  const field = (key:string) => page.locator('#control-'+key)
  const raw = field('raw-seed')
  const source = await raw.inputValue()
  expect(source).not.toMatch(/VARVOL|MINSEP|PACKING|CONS|BREAKAMP/)
  await expect(page.locator('.cell-token').first()).toHaveText('#SYMMOPS')
  await expect(page.locator('.line-number').first()).toHaveText('1')
  await expect(field('MINSEP')).toHaveAttribute('placeholder','自动')
  await expect(field('VARVOL')).toHaveAttribute('placeholder','自动')
  await page.locator('.parameter-more summary').click()
  await expect(field('PACKING')).toHaveAttribute('placeholder','默认 0.3401')
  await expect(field('SLACK')).toHaveValue('25')
  await raw.fill('#SLACK=0.1\n#AUTOSLACK=0.2\n')
  await expect(field('SLACK')).toBeDisabled()
  await next(page).click()
  await expect(raw).toBeFocused()
  await expect(raw).toHaveValue('#SLACK=0.1\n#AUTOSLACK=0.2\n')
  await raw.fill(source)
  await field('VARVOL').fill('22')
  await expect(field('PACKING')).toBeDisabled()
  await expect(page.locator('[data-test=shared-airss-values]')).toContainText('VARVOL')
  await field('VARVOL').clear()
  await expect(raw).toHaveValue(source)
  await field('SLACK').fill('12.5')
  await expect(raw).toHaveValue(/#SLACK=0.125\n/)
  await field('AUTOSLACK').check()
  await expect(field('SLACK')).toBeDisabled()
  await expect(raw).not.toHaveValue(/#SLACK=/)
  await expect(raw).toHaveValue(/#AUTOSLACK=0.125/)
  await page.locator('#initial-slack').fill('20')
  await expect(raw).toHaveValue(/#AUTOSLACK=0.2\n/)
  await field('AUTOSLACK').uncheck()
  await expect(field('SLACK')).toHaveValue('12.5')
  await expect(raw).not.toHaveValue(/AUTOSLACK/)
  await field('AUTOSLACK').check()
  await page.locator('#initial-slack').fill('30')
  for (const [key,value] of Object.entries({PACKING:'0.38',CONS:'0.35',ACONS:'0.52',BREAKAMP:'0.01',MINSEP:'1.2-2.0'})) {
    await field(key).fill(value)
    await expect(raw).toHaveValue(new RegExp('#'+key+'='+value))
  }
  await field('CONS').fill('1.5')
  await next(page).click()
  await expect(field('CONS')).toBeFocused()
  await expect(raw).toHaveValue(/#CONS=0.35/)
  await field('CONS').fill('0.35')
  page.once('dialog',d=>d.accept())
  await field('SYMMNO').fill('62, 139, 221-230')
  await expect(raw).not.toHaveValue(/#SYMMOPS=/)
  await expect(raw).toHaveValue(/#SYMMNO=62,139,221-230/)
  await page.locator('[data-test=formulas]').fill('NaCl')
  await page.getByRole('button',{name:'添加元素对'}).click()
  await page.getByLabel('元素一 1').fill('Na')
  await page.getByLabel('元素二 1').fill('Cl')
  await page.getByLabel('间距 1').fill('2.1-2.6')
  await expect(raw).toHaveValue(/#MINSEP=1.2-2.0 Na-Cl=2.1-2.6/)
  const saved = await saveTemplate(page,'范围与列表')
  expect(saved.seed).toEqual(await raw.inputValue())
  await raw.fill('#SYMMNO=225,227\n#MINSEP=1-2 Na-Cl=2-3\n#AUTOSLACK=0.12\n#PACKING=0.45\n#OTHER=<b>custom</b>\n')
  await expect(field('SYMMNO')).toHaveValue('225,227')
  await expect(field('MINSEP')).toHaveValue('1-2')
  await expect(page.getByLabel('间距 1')).toHaveValue('2-3')
  await expect(page.locator('#initial-slack')).toHaveValue('12')
  await expect(page.locator('.cell-source b')).toHaveCount(0)
  await expect(field('PACKING')).toHaveValue('0.45')
  await page.getByText('恢复参数默认值').click()
  await expect(raw).toHaveValue(/#OTHER=<b>custom<\/b>/)
  await expect(raw).not.toHaveValue(/#(AUTOSLACK|PACKING|MINSEP|SYMMNO)/)
  await expect(field('SLACK')).toHaveValue('25')
})

test('saved symmetry pins survive the split and sampling fields keep separate pins by mode', async ({page,launch}) => {
  await page.route('**/api/v1/environments',async route=>{
    const data = await (await route.fetch()).json()
    data.settings.pinned = {'airss.formula':['SYMMETRY','element_pairs','NFORM']}
    await route.fulfill({json:data})
  })
  await begin(page,launch)
  await openDrawer(page, 'generation')
  await expect(page.locator('[data-pin=SYMMOPS]')).toHaveAttribute('aria-pressed','true')
  await expect(page.locator('[data-pin=element_pairs]')).toHaveAttribute('aria-pressed','true')
  await expect(page.locator('[data-pin=VARVOL]')).toHaveAttribute('aria-pressed','false')
  await chooseMethod(page, 'mattergen.chemical_system')
  await page.locator('.parameter-more summary').click()
  const pin = page.locator('[data-pin=seed]')
  await pin.click()
  await expect(pin).toHaveAttribute('aria-pressed','true')
  await parameter(page,'seed').fill('99')
  await chooseMethod(page, 'mattergen.unconditional')
  await expect(pin).toHaveAttribute('aria-pressed','false')
  await expect(parameter(page,'seed')).toHaveValue('2718')
  await chooseMethod(page, 'mattergen.chemical_system')
  await expect(pin).toHaveAttribute('aria-pressed','true')
  await expect(parameter(page,'seed')).toHaveValue('99')
})

test('paired targets, CSV replacement, profiles, sampler switches and experimental drafts', async ({page,launch}) => {
  test.setTimeout(110_000)
  const errors: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  await page.route('**/environments/local/generators', async route => {
    const catalog = await (await route.fetch()).json()
    for (const generator of ['mattergen','crystalflow']) {
      for (const [model_id, spec] of Object.entries(catalog.generators[generator].models) as [string, {mode:string}][]) {
        if (model_id === 'ml_bulk_modulus') continue
        catalog.profiles.push({ name:model_id, generator, model_id, mode:spec.mode, kind:'task',
          available:true, parameters:{},tasks:[],runtime:{device:'cuda'} })
      }
    }
    catalog.profiles.push({ name:'another-gap',generator:'mattergen',model_id:'dft_band_gap',mode:'property',
      kind:'task',available:true,parameters:{seed:4242},tasks:[],runtime:{device:'cuda'} })
    await route.fulfill({json:catalog})
  })
  await page.route('**/environments/local/diagnostics', route => route.fulfill({json:{checks:[]}}))
  await begin(page,launch)
  await chooseMethod(page, 'mattergen.property')
  const model = page.locator('[data-test=target-model]')
  const profile = page.locator('[data-test=profile]')
  const rows = page.locator('[data-test=property-tasks]')
  await expect(model).toHaveValue('dft_band_gap')
  await expect(model.locator('option')).toHaveCount(6)
  await expect(profile).toHaveValue('dft_band_gap')
  await expect(rows).toContainText('eV')
  const gap = page.locator('[data-test=target-dft_band_gap]')
  await gap.fill('1.0')
  await profile.selectOption('another-gap')
  await expect(gap).toHaveValue('1.0')
  await rows.locator('summary').click()
  await rows.locator('[data-test=target-paste]').fill('first\t1\nsecond\t2\nthird\t3')
  await rows.getByRole('button',{name:'替换任务'}).click()
  await expect(gap).toHaveCount(3)
  await expect(page.locator('.generation-body')).toContainText('3 × 10 = 30')
  await model.selectOption('ml_bulk_modulus')
  await expect(page.getByRole('button',{name:'配置此模型'})).toBeVisible()
  await expect(rows).toContainText('> 0')
  await model.selectOption('space_group')
  await page.locator('[data-test=target-space_group]').fill('231')
  await next(page).click()
  await expect(page.locator('[data-test=target-space_group]')).toBeFocused()
  await model.selectOption('chemical_system_energy_above_hull')
  await rows.locator('summary').click()
  const csv = rows.locator('[data-test=target-csv]')
  const upload = (text:string) => csv.setInputFiles({name:'targets.csv',mimeType:'text/csv',buffer:Buffer.from(text)})
  await upload('task_id,energy_above_hull,elements\na,0.05,"Li,O"\nb,0.01,Si-O')
  await expect(page.locator('[data-test=target-elements]')).toHaveCount(2)
  await upload('task_id,energy_above_hull,elements\na,0.01,Li-O\na,0.02,Si-O')
  await expect(rows.getByRole('alert')).toContainText('3')
  await expect(page.locator('[data-test=target-energy_above_hull]').first()).toHaveValue('0.05')
  await rows.getByRole('button',{name:'添加任务'}).click()
  await expect(page.locator('[data-test=task-id]').last()).toHaveValue('task-3')
  await rows.getByRole('button',{name:'移除'}).last().click()
  const value = await saveTemplate(page,'联合性质')
  expect(value.generation.tasks.map((item:{conditions:unknown})=>item.conditions)).toEqual([
    {elements:['Li','O'],energy_above_hull:0.05},{elements:['Si','O'],energy_above_hull:0.01},
  ])
  await model.selectOption('dft_band_gap')
  await expect(profile).toHaveValue('another-gap')
  await expect(gap).toHaveCount(3)
  await expect(gap.last()).toHaveValue('3')
  await expect(parameter(page,'seed')).toHaveValue('4242')
  await chooseMethod(page, 'crystalflow.property')
  await expect(profile).toHaveValue('CSP-mp-calypso-60')
  await expect(parameter(page,'dataset')).toHaveCount(0)
  await page.locator('[data-test=target-formula]').fill('Si3O6')
  await page.locator('[data-test=target-pressure]').fill('10')
  await model.selectOption('DNG-mp-20-Ef')
  await page.locator('[data-test=target-formation_energy_per_atom]').fill('-2')
  await openDrawer(page, 'generation')
  await page.locator('.parameter-more summary').click()
  await expect(parameter(page,'anneal_type')).toBeDisabled()
  await parameter(page,'guide_factor').fill('1.4')
  await parameter(page,'anneal_type').check()
  await parameter(page,'anneal_slope').fill('1')
  await parameter(page,'dataset').selectOption('alex_20')
  await parameter(page,'step_lr').fill('0.4')
  await expect(parameter(page,'ode_steps')).toBeDisabled()
  await expect(parameter(page,'ode_steps')).toHaveValue('2')
  await expect(page.locator('[data-test=effective-steps]')).toContainText('积分步数 2')
  const saved = await saveTemplate(page,'形成能')
  expect(saved.generation.parameters).not.toHaveProperty('ode_steps')
  expect(saved.generation.parameters).toMatchObject({step_lr:0.4,dataset:'alex_20',anneal_type:true})
  await model.selectOption('CSP-mp-calypso-60')
  await expect(page.locator('[data-test=target-pressure]')).toHaveValue('10')
  await expect(parameter(page,'anneal_type')).toHaveCount(0)
  await chooseMethod(page, 'mattergen.property')
  await model.selectOption('chemical_system_energy_above_hull')
  const saving = page.waitForResponse(r=>r.url().endsWith('/draft') && r.request().method()==='POST')
  await page.getByRole('button',{name:'保存草稿'}).click()
  const response = await saving
  expect(response.ok(),await response.text()).toBeTruthy()
  expect(response.request().postDataJSON().settings.generation).toEqual(value.generation)
  await page.locator('nav').getByRole('button',{name:'计算环境'}).click()
  await page.getByRole('tab',{name:'结构搜索'}).click()
  await page.getByText(/返回实验草稿/).click()
  await expect(model).toHaveValue('chemical_system_energy_above_hull')
  await expect(page.locator('[data-test=target-elements]').nth(1)).toHaveValue('Si-O')
  await expect(page.locator('[data-test=task-id]').nth(1)).toHaveValue('b')
  expect(errors).toEqual([])
})

test('fixed lattice and sites restore in a template copy and reject incompatible settings', async ({page,launch}) => {
  await begin(page,launch)
  await chooseMethod(page, 'pyxtal.formula')
  await page.locator('[data-test=formulas]').fill('NaCl')
  await openDrawer(page, 'generation')
  await page.locator('.parameter-more summary').click()
  await parameter(page,'hall_number').selectOption('523')
  await parameter(page,'lattice').check()
  await expect(parameter(page,'factor')).toBeDisabled()
  await page.locator('[data-test=add-site]').click()
  await page.locator('[data-test=site-element]').fill('Na')
  await page.locator('[data-test=site-wyckoff]').selectOption('4a')
  await page.locator('[data-test=site-coords]').check()
  await page.locator('[data-test=add-distance]').click()
  await page.locator('[data-test=pair-0]').fill('Cl')
  await page.locator('[data-test=pair-1]').fill('Na')
  const saved = await saveTemplate(page,'晶格与位点')
  expect(saved.generation.parameters).not.toHaveProperty('factor')
  await page.locator('#sidebar [data-nav=templates]').click()
  await page.locator('[data-test=discard]').click()
  await page.getByRole('button',{name:'使用副本'}).click()
  await openDrawer(page, 'generation')
  await expect(page.locator('[data-test=site-wyckoff]')).toHaveValue('4a')
  await expect(page.locator('[data-test=pair-0]')).toHaveValue('Cl')
  await expect(parameter(page,'lattice')).toBeChecked()
  await expect(parameter(page,'factor')).toBeDisabled()
  await parameter(page,'space_group').fill('227')
  await expect(page.locator('[data-test=site-wyckoff]')).toHaveClass(/invalid/)
  await closeDrawer(page)
  await next(page).click()
  await expect(page.locator('[data-test=site-wyckoff]')).toBeFocused()
  await parameter(page,'space_group').fill('225')
  await expect(page.locator('[data-test=site-wyckoff]')).not.toHaveClass(/invalid/)
  const checking = page.waitForResponse(/experiments\/validate$/)
  await next(page).click()
  const response = await checking
  expect(response.ok(),await response.text()).toBeTruthy()
  expect(response.request().postDataJSON().settings.generation).toEqual(saved.generation)
})

test('form edits only reload the Hall table when the setting changes and explain inactive correction once', async ({page,launch}) => {
  await begin(page,launch)
  const requests: string[] = []
  page.on('request', request => {
    if (request.url().includes('/pyxtal-symmetry?')) requests.push(request.url())
  })
  await chooseMethod(page, 'pyxtal.formula')
  await openDrawer(page, 'generation')
  await page.locator('.parameter-more summary').click()
  await expect(parameter(page,'hall_number').locator('option[value="523"]')).toHaveCount(1)
  await page.clock.install()
  await parameter(page,'seed').fill('30')
  await page.clock.runFor(300)
  expect.soft(requests).toHaveLength(1)
  await parameter(page,'space_group').fill('166')
  await page.clock.runFor(300)
  await expect(parameter(page,'hall_number').locator('option[value="459"]')).toHaveCount(1)
  await chooseMethod(page, 'mattergen.property')
  await page.locator('.parameter-more summary').click()
  await parameter(page,'n_steps_corrector').fill('0')
  await expect(page.getByText(/^校正已关闭/)).toHaveCount(1)
  for (const name of ['position_snr','cell_snr','position_max_step_size','cell_max_step_size']) {
    await expect(parameter(page,name)).toBeDisabled()
  }
  await parameter(page,'n_steps_corrector').fill('1')
  await expect(parameter(page,'cell_max_step_size')).toBeEnabled()
})
