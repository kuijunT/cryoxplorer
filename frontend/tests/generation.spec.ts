import type { Page } from '@playwright/test'
import { test, expect } from './localAgent'

test.skip(process.platform !== 'linux' || process.env.CRYOX_STORAGE_GUI !== '1', 'Uses the local Core method catalog')

const methods = [
  ['airss.formula', '通用随机搜索', '盐类随机搜索'],
  ['pyxtal.formula', '按对称位点生成', '岩盐结构'],
  ['tcsp.formula', '原型替换', '钙钛矿替换'],
  ['mattergen.chemical_system', '限定元素集合', '锂氧体系'],
  ['crystalflow.formula', '固定晶胞组成', '固定八原子晶胞'],
  ['mattergen.unconditional', '扩散生成', '扩散采样'],
  ['crystalflow.unconditional', '流模型生成', '流模型采样'],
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

async function start(page: Page) {
  await page.locator('.screen-head .primary').click()
  await page.locator('[data-test=name]').fill('晶体结构搜索')
  await next(page).click()
  await expect(page.locator('.steps button')).toHaveCount(4)
  await expect(page.locator('.summary')).toHaveCount(0)
  await expect(page.locator('.method-group-title[aria-expanded=true]')).toHaveCount(4)
  await expect(page.locator('.method-group .method-link')).toHaveCount(7)
  await expect(page.locator('.generation-step')).not.toContainText(/airss|pyxtal|tcsp|mattergen|crystalflow/i)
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

test('seven methods save only the active form and reopen in a validated copy', async ({page,launch},info) => {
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
      catalog.profiles.push({name:'resource-'+i,generator,mode,kind:'formula',available:true,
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
  const saved = []
  for (const [i,[key,title,template]] of methods.entries()) {
    await choice(page,key).click()
    await expect(page.locator('[data-test=method-name]')).toHaveText(title)
    await expect(page.locator('.method-link[aria-pressed=true]')).toHaveCount(1)
    if (i>=2) await page.locator('[data-test=profile]').selectOption('resource-'+i)
    if (i===0) await page.locator('[data-test=formulas]').fill('NaCl')
    if (i===1) {
      await expect(page.locator('[data-test=formulas]')).toHaveValue('NaCl')
      await expect(page.locator('.cell-preview')).toContainText('Na4Cl4 · 8 个原子')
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
      if (i>=5) expect(value.generation.tasks[0].conditions).toEqual({})
    }
    saved.push(value)
  }
  await choice(page,'mattergen.chemical_system').click()
  await expect(parameter(page,'diffusion_guidance_factor')).toHaveValue('3.5')
  await expect(page.locator('[data-test=task-input]')).toHaveValue('Li O')
  await expect(page.locator('[data-test=attempts]')).toHaveValue('13')
  const library = page.locator('nav').getByRole('button',{name:'参数模板'})
  await library.click()
  await expect(page.locator('.template-entry')).toHaveCount(7)
  await page.getByRole('searchbox').fill('pyxtal')
  await expect(page.locator('.template-entry')).toHaveCount(1)
  await page.getByRole('searchbox').fill('')
  await page.locator('.template-entry').filter({hasText:'岩盐结构'}).locator('summary').first().click()
  await expect(page.locator('.el-message')).toHaveCount(0)
  await page.locator('.template-list h3').first().click()
  await page.screenshot({path:info.outputPath('templates-zh.png'),fullPage:true})
  for (const [i,[key,title]] of methods.entries()) {
    await choice(page,key).click()
    await expect(page.locator('.template-entry')).toHaveCount(1)
    await page.getByRole('button',{name:'使用副本'}).click()
    await next(page).click()
    await expect(choice(page,key)).toHaveAttribute('aria-pressed','true')
    await expect(page.locator('[data-test=attempts]')).toHaveValue(String(i+10))
    await next(page).click()
    const request = page.waitForRequest(/experiments\/validate$/)
    await next(page).click()
    const sent = (await request).postDataJSON().settings
    expect(sent.check_environment).toBe(true)
    delete sent.check_environment
    expect({...sent,name:saved[i].name}).toEqual(saved[i])
    await expect(page.locator('.steps .current')).toContainText('确认提交')
    await expect(page.locator('.summary')).toContainText(title)
    await library.click()
  }
  expect(submissions).toEqual([])
  expect(errors).toEqual([])
})

test('pin layout survives reload and invalid advanced values are revealed', async ({page,launch},info) => {
  await begin(page, launch)
  const group = page.locator('.method-group-title').first()
  await group.press('Enter')
  await expect(choice(page,'pyxtal.formula')).toBeHidden()
  await group.press('Space')
  await choice(page,'pyxtal.formula').press('Enter')
  await page.locator('[data-test=formulas]').fill('NaCl')
  const more = page.locator('.parameter-more')
  await more.locator('summary').click()
  const pin = page.locator('[data-pin=factor]')
  await parameter(page,'factor').fill('1.25')
  await pin.click()
  await expect(pin).toHaveAttribute('aria-pressed','true')
  await parameter(page,'symprec').fill('0')
  await more.locator('summary').click()
  await expect(more.locator('summary')).toContainText('已修改 1')
  await next(page).click()
  await expect(parameter(page,'symprec')).toBeVisible()
  await expect(parameter(page,'symprec')).toBeFocused()
  await parameter(page,'symprec').fill('0.02')
  await choice(page,'airss.formula').click()
  await more.locator('summary').click()
  const seedPin = page.locator('[data-pin=raw-seed]')
  await seedPin.click()
  await expect(seedPin).toHaveAttribute('aria-pressed','true')
  await choice(page,'pyxtal.formula').click()
  await expect(parameter(page,'factor')).toHaveValue('1.25')
  await expect(parameter(page,'factor')).toBeVisible()
  await page.reload()
  await expect(page.locator('.toolbar .environment')).toHaveText('Linux')
  await start(page)
  await expect(seedPin).toHaveAttribute('aria-pressed','true')
  await expect(page.locator('#control-raw-seed')).toBeVisible()
  await choice(page,'pyxtal.formula').click()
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
  await page.setViewportSize({width:390,height:844})
  await page.locator('.toolbar .theme-toggle').click()
  const picker = page.locator('[data-test=method-picker]')
  await expect(picker).toBeVisible()
  await picker.press('Enter')
  await expect(choice(page,'mattergen.unconditional')).toBeVisible()
  await choice(page,'crystalflow.formula').click()
  await expect(picker).toHaveAttribute('aria-expanded','false')
  await expect(page.locator('[data-test=task-input]')).toHaveValue('')
  await expect(page.locator('.generation-step')).toContainText('register compatible resources')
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
  await next(page).click()
  await expect(page.getByText(/Select a registered resource under Structure generation/).first()).toBeVisible()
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
  const select = page.locator('#control-SYMMETRY')
  await expect(select).toHaveValue('SYMMOPS')
  page.once('dialog', d => d.dismiss())
  await select.selectOption('SYMMNO')
  await expect(select).toHaveValue('SYMMOPS')
  page.once('dialog', d => d.accept())
  await select.selectOption('SYMMNO')
  await page.getByLabel('SYMMNO',{exact:true}).fill('225')
  await page.getByLabel('MINSEP',{exact:true}).fill('1.8')
  await expect(page.locator('.method-totals')).toContainText('2,000')
  await expect(page.locator('.method-ready')).toBeVisible()
  await page.locator('[data-test=method-name]').click()
  await page.screenshot({path:info.outputPath('generation-zh.png'),fullPage:true})
  await formulas.fill('NaCl')
  await count.fill('12')
  await page.locator('.parameter-more > summary').click()
  await page.locator('#control-SYSTEM').selectOption('Cubi')
  await page.getByRole('button',{name:'添加规则'}).click()
  await page.getByLabel('元素一 1').fill('Na')
  await page.getByLabel('元素二 1').fill('Cl')
  await page.getByLabel('间距 1').fill('2.4')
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
  await expect(select).toHaveValue('SYMMOPS')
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
  await expect(select).toHaveValue('SYMMNO')
  const partial = await raw.inputValue()
  expect(partial).toContain('#CUSTOM=keep')
  expect(partial).toContain('#SYMMNO=225')
  expect(partial).toContain('#MINSEP=1.4')
  expect(partial).not.toMatch(/Na|retained-in-source|#SYMMOPS/)
  await choice(page,'pyxtal.formula').click()
  await expect(formulas).toHaveValue('KCl')
  await expect(page.locator('[data-test=apply-template]')).toBeDisabled()
  await choice(page,'airss.formula').click()
  await expect(raw).toHaveValue(partial)
})

test('an unfinished seed survives switches and local draft recovery without entering the submitted settings', async ({page,launch}) => {
  await begin(page,launch)
  await page.locator('[data-test=formulas]').fill('NaCl')
  await page.locator('.parameter-more > summary').click()
  const raw = page.locator('#control-raw-seed')
  await raw.fill('#NFORM=3\n#CUSTOM=xyz\n#MINSEP=1.4\n')
  await page.getByRole('button',{name:'添加规则'}).click()
  await page.getByLabel('元素一 1').fill('Na')
  await choice(page,'pyxtal.formula').click()
  await expect(choice(page,'pyxtal.formula')).toHaveAttribute('aria-pressed','true')
  await choice(page,'airss.formula').click()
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
  await choice(page,'pyxtal.formula').click()
  await parameter(page,'formula_units').fill('4')
  await next(page).click()
  const saving = page.waitForResponse(r=>r.url().endsWith('/draft') && r.request().method()==='POST')
  await page.getByRole('button',{name:'保存草稿'}).click()
  const old = (await saving).request().postDataJSON()
  delete old.flowVersion
  old.step = 3
  await page.route('**/environments/local/draft', r=>r.fulfill({json:old}))
  await page.locator('nav').getByRole('button',{name:'计算环境'}).click()
  const checking = page.waitForRequest(r=>r.url().endsWith('/diagnostics') && r.postDataJSON().target.generator==='pyxtal')
  await page.getByText(/返回实验草稿/).click()
  await checking
  await expect(page.locator('.steps .current')).toContainText('弛豫与资源')
  await expect(next(page)).toHaveText('检查参数')
  await expect(page.locator('.summary')).toContainText('按对称位点生成')
  await page.getByRole('button',{name:'上一步'}).click()
  await expect(parameter(page,'space_group')).toHaveValue('225')
})

test('a partial model template keeps the task, profile and resource settings of the destination', async ({page,launch}) => {
  await page.route('**/environments/local/generators',async route=>{
    const catalog = await (await route.fetch()).json()
    for (const name of ['source','destination']) {
      catalog.profiles.push({name,generator:'crystalflow',mode:'formula',kind:'task',available:true,
        parameters:{}, tasks:[], runtime:{device:'cuda'}})
    }
    await route.fulfill({json:catalog})
  })
  await begin(page,launch)
  await choice(page,'crystalflow.formula').click()
  const profile = page.locator('[data-test=profile]')
  const condition = page.locator('[data-test=task-input]')
  const count = page.locator('[data-test=attempts]')
  const id = page.locator('[data-test=task-id]')
  await profile.selectOption('source')
  await id.fill('nacl')
  await condition.fill('Na4Cl4')
  await count.fill('25')
  await parameter(page,'ode_steps').fill('70')
  await saveTemplate(page,'固定晶胞')
  await profile.selectOption('destination')
  await id.fill('kcl')
  await condition.fill('K4Cl4')
  await count.fill('7')
  await next(page).click()
  await page.locator('.resource-controls-form summary').click()
  await page.locator('[data-test=chunk]').fill('2')
  await page.getByRole('button',{name:'上一步'}).click()
  await page.locator('[data-test=apply-template]').click()
  const dialog = page.locator('.el-dialog:visible')
  await expect(dialog.locator('.template-changes')).toContainText('积分步数')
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
  await page.locator('.screen-head .primary').click()
  await page.locator('[data-test=name]').fill('重试')
  await next(page).click()
  await page.locator('[data-test=formulas]').fill('KCl')
  await expect(next(page)).toBeDisabled()
  await page.getByRole('button',{name:'重新加载算法目录'}).click()
  await expect(next(page)).toBeEnabled()
  await choice(page,'replay').click()
  await expect(page.locator('.parameter-groups')).toHaveCount(0)
  await expect(page.locator('[data-test=apply-template]')).toHaveCount(0)
  await expect(page.getByRole('button',{name:'保存为模板'})).toBeDisabled()
  await next(page).click()
  await expect(page.locator('.steps .current')).toContainText('结构生成')
  await choice(page,'pyxtal.formula').click()
  await expect(page.locator('[data-test=formulas]')).toHaveValue('KCl')
  await page.getByLabel('使用独立任务编号').check()
  await expect(page.locator('[data-test=task-input]')).toHaveValue('KCl')
})

test('changing between formula and task views keeps edited inputs and explicit identifiers', async ({page,launch}) => {
  await begin(page,launch)
  await choice(page,'pyxtal.formula').click()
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
  await choice(page,'mattergen.chemical_system').click()
  await expect(page.locator('[data-test=task-input]')).toHaveValue('')
  await choice(page,'pyxtal.formula').click()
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
  await page.locator('nav').getByRole('button',{name:'参数模板'}).click()
  await choice(page,'unknown').click()
  await page.getByRole('button',{name:'使用副本'}).click()
  await next(page).click()
  await expect(page.locator('[data-test=method-name]')).toHaveText('待确认方法')
  await expect(page.locator('.method-link[aria-pressed=true]')).toHaveCount(0)
  await expect(page.getByRole('button',{name:'保存为模板'})).toBeDisabled()
  await expect(next(page)).toBeDisabled()
  await choice(page,'mattergen.chemical_system').click()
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
  await expect(page.locator('#control-SYMMETRY option[value=SYMMNO]')).toHaveCount(0)
  await expect(page.locator('#control-SYSTEM')).toHaveCount(0)
  await expect(page.locator('#control-element_pairs')).toHaveCount(0)
  await choice(page,'pyxtal.formula').click()
  await expect(parameter(page,'factor')).toHaveCount(0)
  await expect(parameter(page,'symprec')).toHaveCount(0)
  await expect(parameter(page,'space_group')).toHaveValue('225')
  await next(page).click()
  const response = page.waitForResponse(/experiments\/validate$/)
  await next(page).click()
  const result = await response
  expect(result.ok(), await result.text()).toBe(true)
  expect(result.request().postDataJSON().settings.generation.parameters).toEqual({
    space_group:225, formula_units:4, seed:2718, max_count:10,
  })
  await expect(page.locator('.steps .current')).toContainText('确认提交')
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
  await page.locator('.screen-head .primary').click()
  await page.locator('[data-test=name]').fill('旧计算端')
  await next(page).click()
  await expect(page.getByLabel('输入类型')).toBeVisible()
  await expect(page.locator('.method-menu')).toHaveCount(0)
  await expect(page.locator('#control-SYMMETRY option[value=SYMMNO]')).toHaveCount(0)
  await page.locator('[data-test=formulas]').fill('Si')
  await page.locator('#control-NFORM').fill('2')
  await next(page).click()
  const response = page.waitForResponse(/experiments\/validate$/)
  await next(page).click()
  const result = await response
  expect(result.ok(), await result.text()).toBe(true)
  const {settings} = result.request().postDataJSON()
  expect(settings).not.toHaveProperty('generation')
  expect(settings).not.toHaveProperty('check_environment')
  expect((await result.json()).seed).toContain('#NFORM=2')
  await expect(page.locator('.steps .current')).toContainText('确认提交')
  expect(requests).toEqual([])
})
