import type { Page, TestInfo } from '@playwright/test'
import { expect, test } from './session'

async function capture(page: Page, info: TestInfo, name: string) {
  await page.evaluate(() => document.fonts.ready)
  await expect(page.locator('.el-message')).toHaveCount(0)
  await page.screenshot({ path: info.outputPath(name+'.png'), animations: 'disabled' })
}

test('bilingual dashboard and resource charts share the experiment context', async ({page,launch},info) => {
  await page.goto(launch)
  await page.locator('[data-test=welcome-demo]').click()
  await expect(page.locator('.preview-caption strong')).toBeVisible()
  await expect(page.locator('.ring canvas')).toHaveCount(1)
  await expect(page.locator('.canvas canvas')).toHaveCount(1)
  await capture(page,info,'workbench-zh')
  await page.locator('.theme-toggle').click()
  await expect(page.locator('html')).toHaveAttribute('data-theme','dark')
  await capture(page,info,'workbench-dark-zh')
  await page.locator('.theme-toggle').click()
  await page.locator('.toolbar .language').click()
  await expect(page.locator('h1')).toHaveText('Overview')
  await capture(page,info,'workbench-en')
  const run = page.locator('.run-title').first()
  const name = await run.innerText()
  await run.click()
  await page.getByRole('tab',{name:'Resources'}).click()
  await expect(page.locator('.resource-plot canvas')).toHaveCount(4)
  await expect(page.locator('h1')).toHaveText(name)
  await capture(page,info,'workbench-resources-en')
  await page.locator('.toolbar .language').click()
  await expect(page.getByRole('tab',{name:'资源监控'})).toHaveAttribute('aria-selected','true')
  await capture(page,info,'workbench-resources-zh')
})

test('module navigation, stable candidate and filtered list round trip', async ({ page, launch }, info) => {
  const errors: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  await page.goto(launch)
  await page.locator('[data-test=welcome-demo]').click()
  const side = page.locator('#sidebar')
  const management = side.getByRole('button',{name:'全部实验',exact:true})
  const templates = side.getByRole('button',{name:'参数模板',exact:true})
  await expect(side).not.toContainText(/结果分析|结构查看|日志中心|模型训练|结构搜索/)
  await expect(page.locator('h1')).toHaveText('工作台')
  const history = page.locator('.rail-history button')
  await expect(history).toHaveCount(5)
  expect(new Set(await history.allTextContents()).size).toBe(5)
  await templates.press('Space')
  await expect(page.locator('h1')).toHaveText('参数模板')
  await expect(page.locator('.method-tree')).toBeHidden()
  await management.click()
  await expect(page.locator('h1')).toHaveText('全部实验')
  await expect(page.getByRole('tab',{name:'实验列表'})).toHaveCount(0)
  await capture(page, info, 'experiment-list')
  const filter = page.getByPlaceholder('搜索实验、体系或方法')
  await filter.fill('KCl')
  await page.getByLabel('排序',{exact:true}).selectOption('name')
  await page.locator('.run-title').click()
  await expect(page.getByRole('tab',{name:'实验概览'})).toHaveAttribute('aria-selected','true')
  await expect(page.getByRole('tab')).toHaveCount(6)
  await capture(page, info, 'overview')
  const analysis = page.getByRole('tab',{name:'结果分析'})
  await page.locator('.run-overview').getByRole('button',{name:'MgO',exact:true}).click()
  await expect(analysis).toHaveAttribute('aria-selected','true')
  await expect(page.locator('.candidate-panel h2')).toHaveText('MgO')
  await page.locator('.composition-list button').filter({hasText:'NaCl'}).click()
  await expect(page.locator('.candidate-panel h2')).toHaveText('NaCl')
  await page.getByLabel('Top N').fill('250')
  const candidates = page.locator('.candidate-panel tbody tr')
  await expect(candidates).toHaveCount(100)
  await page.getByRole('button',{name:'下一页',exact:true}).click()
  await expect(candidates.first().locator('td').nth(1)).toHaveText('101')
  const selected = candidates.nth(24)
  const id = await selected.locator('b').innerText()
  const scroller = page.locator('.candidate-panel .table-scroll')
  await selected.scrollIntoViewIfNeeded()
  const scroll = await scroller.evaluate(el => el.scrollTop)
  expect(scroll).toBeGreaterThan(0)
  await selected.getByRole('button',{name:'查看'}).click()
  await expect(page.locator('.viewer-grid canvas')).toHaveCount(2)
  await expect(page.getByRole('combobox',{name:'候选结构',exact:true}).locator('option:checked')).toContainText(id)
  await capture(page, info, 'viewer')
  await analysis.click()
  await expect(page.locator('.candidate-panel tr.selected b')).toHaveText(id)
  await expect.poll(()=>scroller.evaluate(el => el.scrollTop)).toBe(scroll)
  await expect(page.getByLabel('Top N')).toHaveValue('250')
  await page.locator('.detail-crumb').getByRole('button',{name:'全部实验'}).click()
  await expect(filter).toHaveValue('KCl')
  await expect(page.getByLabel('排序',{exact:true})).toHaveValue('name')
  await page.reload()
  await history.filter({hasText:'NaCl'}).click()
  await expect(analysis).toHaveAttribute('aria-selected','true')
  await expect(page.locator('.candidate-panel tr.selected b')).toHaveText(id)
  await expect(candidates.first().locator('td').nth(1)).toHaveText('101')
  await expect.poll(()=>scroller.evaluate(el => el.scrollTop)).toBe(scroll)
  await page.getByRole('button',{name:'焓分布'}).click()
  await expect(page.locator('.result-chart .plot canvas')).toBeVisible()
  await page.getByRole('button',{name:'导出结果'}).click()
  await expect(page.getByRole('radio',{name:'按任务和组成分目录'})).toBeChecked()
  await capture(page, info, 'export')
  await page.getByRole('radio',{name:'平铺保存'}).check()
  const exported = page.waitForRequest(/\/export$/)
  await page.getByRole('button',{name:'下载 ZIP'}).click()
  expect((await exported).postDataJSON().layout).toBe('flat')
  expect(errors).toEqual([])
})

test('lost candidate identities return to their composition and failed local reads can retry', async ({page, launch}) => {
  await page.goto(launch)
  await page.locator('[data-test=welcome-demo]').click()
  const open = page.locator('.run-title').filter({hasText:'NaCl'})
  const back = page.locator('#sidebar').getByRole('button',{name:'全部实验',exact:true})
  await open.click()
  await page.getByRole('tab',{name:'结果分析'}).click()
  await page.locator('.composition-list button').filter({hasText:'NaCl'}).click()
  await page.locator('.candidate-panel tr.selected').getByRole('button',{name:'查看'}).click()
  await expect(page.locator('.viewer-grid canvas')).toHaveCount(2)
  await back.click()
  let missing = true
  await page.route('**/experiments/*/view', async route => {
    if (route.request().method() !== 'GET') return route.continue()
    if (!missing) return route.fulfill({status:503,json:{detail:'Test read error'}})
    const response = await route.fetch()
    const data = await response.json()
    expect(data.view.selection).toBeTruthy()
    await route.fulfill({response,json:{...data,candidate_id:null,incomplete:false}})
  })
  await open.click()
  await expect(page.locator('.candidate-panel h2')).toHaveText('NaCl')
  await expect(page.getByText('原候选已不可用，已返回对应组成。')).toBeVisible()
  await back.click()
  missing = false
  await open.click()
  await expect(page.getByText('无法读取本机浏览位置。')).toBeVisible()
  await page.unroute('**/experiments/*/view')
  await page.getByRole('button',{name:'重试',exact:true}).click()
  await expect(page.locator('.candidate-panel h2')).toHaveText('NaCl')
})

test('finished results wait for supervisor and scheduler confirmation before recycling', async ({page,launch}) => {
  await page.route(/\/experiments(?:\/[^/]+\/status)?$/, async route => {
    const response = await route.fetch()
    const json = await response.json()
    for (const row of Array.isArray(json) ? json : [json]) {
      if (row.state) row.state.execution_pending = true
    }
    await route.fulfill({response, json})
  })
  await page.goto(launch)
  await page.locator('[data-test=welcome-demo]').click()
  await page.locator('#sidebar').getByRole('button',{name:'全部实验',exact:true}).click()
  const rows = page.locator('.experiment-list tbody tr')
  await expect(rows).toHaveCount(5)
  await expect(rows.getByRole('checkbox',{disabled:true})).toHaveCount(5)
  await rows.nth(1).locator('.run-title').click()
  await expect(page.getByText('计算进程或调度状态仍需确认，暂时不能移入回收站。')).toBeVisible()
})

test('local bin hides sources and statistics, rejects active rows, restores in batches', async ({ page, launch }, info) => {
  await page.goto(launch)
  await page.locator('[data-test=welcome-demo]').click()
  const management = page.locator('#sidebar').getByRole('button',{name:'全部实验',exact:true})
  await management.click()
  const rows = page.locator('.experiment-list tbody tr')
  await expect(rows).toHaveCount(5)
  await expect(rows.first().getByRole('checkbox')).toBeDisabled()
  await rows.nth(1).getByRole('checkbox').check()
  await rows.nth(2).getByRole('checkbox').check()
  await page.locator('.selection-strip').getByRole('button',{name:'移入回收站'}).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('NaCl · 04')
  await expect(dialog.locator('li')).toHaveCount(2)
  await dialog.getByRole('button',{name:'移入回收站'}).click()
  await expect(rows).toHaveCount(3)
  await page.reload()
  await expect(page.locator('.metrics dd').first()).toHaveText('3')
  await page.keyboard.press('Control+k')
  await page.getByRole('combobox',{name:'搜索实验'}).fill('KCl')
  await expect(page.getByText('没有匹配的实验')).toBeVisible()
  await page.keyboard.press('Escape')
  await management.click()
  await rows.last().locator('.run-menu').click()
  await page.getByRole('menuitem',{name:'移入回收站'}).click()
  await dialog.getByRole('button',{name:'移入回收站'}).click()
  await expect(rows).toHaveCount(2)
  await page.locator('.screen-head').getByRole('button',{name:'回收站'}).click()
  await expect(page.locator('.run-table tbody tr')).toHaveCount(3)
  await expect(page.getByText('永久删除计算文件')).toHaveCount(0)
  await page.getByRole('button',{name:'恢复',exact:true}).first().click()
  await expect(page.locator('.run-table tbody tr')).toHaveCount(2)
  await page.getByRole('checkbox',{name:'选择所有可恢复实验'}).check()
  await capture(page, info, 'bin')
  await page.getByRole('button',{name:/恢复实验 · 2/}).click()
  await expect(page.getByText('回收站为空')).toBeVisible()
  await management.click()
  await expect(rows).toHaveCount(5)
})

// Browser fixture only. Other tests exercise real checksums and file access through the private Linux agent.
async function groupedResults(page: Page, generated: boolean) {
  const tasks = generated ? ['task-1'] : ['Li-O','Fe-O']
  const make = (task: string, composition: string, n: number) => ({
    task, composition, attempted:n, generated:generated?n:0, converged:generated?0:n,
    nonconverged:0, invalid:0, generation_failed:0, minimum:generated?null:-5.614,
  })
  const samples = ['Fe2O3','NaCl','Si','Li2O','Fe3O4','MgO','TiO2','Al2O3','LiCoO2','SiO2']
  for (const anion of ['O','F','Cl']) {
    for (const a of ['Ba','Ca','Sr','Mg','La','Na','K','Rb','Cs','Li','Y']) {
      for (const b of ['Ti','Zr','Sn','Hf','Ta','Nb','Fe','Co','Mn','Ni']) samples.push(a+b+anion+'3')
    }
  }
  const groups = generated ? samples.slice(0,321).map((formula,i)=>make('task-1',formula,i<10?10-Math.floor(i/2):1+i%5))
    : [make('Li-O','Li2O',63),make('Li-O','Li2O2',35),make('Li-O','LiO2',2),
      make('Fe-O','FeO',32),make('Fe-O','Fe2O3',45),make('Fe-O','Fe3O4',23),
      {...make('Fe-O','unclassified',2),converged:0,minimum:null,generation_failed:2}]
  const name = generated?'Materials survey':'氧化物筛选'
  let run = ''
  await page.route('**/api/v1/experiments', async route => {
    const response = await route.fetch()
    const source = (await response.json()).find((e:{name:string}) => e.name.includes('NaCl'))
    if (!source) return route.fulfill({response})
    run = source.id
    const count = groups.reduce((n,g) => n + g.attempted,0)
    const rows = tasks.map(task => {
      const selected = groups.filter(g => g.task===task)
      const attempted = selected.reduce((n,g)=>n+g.attempted,0)
      const failed = selected.reduce((n,g)=>n+g.generation_failed,0)
      return { task_id:task,status:'DONE',attempted,failed,converged:generated?0:attempted-failed,generated:generated?attempted:0 }
    })
    await route.fulfill({response,json:[{...source, name, settings:null, generator:'mattergen', systems:tasks,
      attempts:count,mode:generated?'generate':'search',generation_mode:generated?'unconditional':'chemical_system',
      backend:generated?null:'symmetrix',task_run:true,state:{...source.state,tasks:rows}}]})
  })
  await page.route('**/experiments/*/summary', route => route.fulfill({json:{groups,incomplete:false}}))
  await page.route('**/candidates/*/structure', route => route.fulfill({json:{initial:null,relaxed:null}}))
  await page.route('**/experiments/*/results?*', async route => {
    const params = new URL(route.request().url()).searchParams
    const group = groups.find(g=>g.task===params.get('task') && g.composition===params.get('composition'))!
    const {task,composition,attempted} = group
    const failed = composition === 'unclassified'
    const atoms = Array.from(composition.matchAll(/[A-Z][a-z]?(\d*)/g)).reduce((sum, match)=>sum+Number(match[1]||1),0)
    const rows = Array.from({length:Math.min(10,attempted)},(_,i)=>({
      task,composition, candidate: composition+'-'+String(i+1).padStart(4,'0'),attempt:i+1,experiment:run,
      id: String(i+1).padStart(32,'0'),checksum:String(i+1).padStart(64,'0'),atoms:failed?null:atoms*(1+i%3),
      status:failed?'GENERATION_FAILED':generated?'GENERATED':'CONVERGED',initial:!failed,result:!failed&&!generated,trajectory:false,
      enthalpy:generated||failed?null:-5.614+i*.008,delta:generated||failed?null:8*i,reason:failed?'generation_timeout':null,
    }))
    await route.fulfill({json:{rows,bins:[],trend:[],minimum:group.minimum,count:rows.length,converged:group.converged,insufficient:false}})
  })
  return name
}

for (const generated of [false,true]) {
  test(generated?'hundreds of unconditional compositions without enthalpy':'switch task first and inspect reduced compositions and failures', async ({page,launch},info) => {
    const name = await groupedResults(page,generated)
    const errors: string[] = []
    page.on('pageerror',error=>errors.push(error.message))
    await page.goto(launch)
    await page.locator('[data-test=welcome-demo]').click()
    await page.locator('.run-title').filter({hasText:name}).click()
    await page.getByRole('tab',{name:'结果分析'}).click()
    const task = page.getByRole('combobox',{name:'当前任务'})
    const groups = page.locator('.composition-list button')
    const selected = page.locator('.candidate-panel h2')
    const result = page.locator('.candidate-panel tbody tr')
    if (generated) {
      await expect(task).toHaveCount(0)
      await expect(groups).toHaveCount(12)
      await expect(page.locator('.group-pages')).toContainText('1 / 27')
      await page.getByRole('button',{name:'下一页组成'}).click()
      await expect(page.locator('.group-pages')).toContainText('2 / 27')
      await page.getByLabel('组成排序').selectOption('formula')
      await page.getByPlaceholder('搜索化学式').fill('Fe₂O₃')
      await expect(groups).toHaveCount(1)
      await groups.first().click()
      await expect(selected).toHaveText('Fe₂O₃')
      await expect(page.locator('.candidate-panel')).not.toContainText(/H \(|焓/)
      await expect(result.first()).toContainText('Fe2O3-0001')
      await expect(result.nth(1).locator('td').nth(4)).toContainText('10')
      await page.getByPlaceholder('搜索化学式').clear()
      await page.getByLabel('组成排序').selectOption('count')
      await page.locator('.toolbar .language').click()
      await page.locator('.theme-toggle').click()
      await capture(page,info,'unconditional-dark')
    } else {
      await expect(task).toHaveValue('Li-O')
      await expect(selected).toHaveText('Li₂O')
      await task.selectOption('Fe-O')
      await expect(page.locator('.analysis-toolbar')).toContainText('3 种组成')
      await groups.filter({hasText:'Fe₂O₃'}).click()
      await expect(selected).toHaveText('Fe₂O₃')
      await expect(result).toHaveCount(10)
      await expect(result.nth(1)).toContainText('Fe2O3-0002')
      await capture(page,info,'task-compositions')
      await groups.filter({hasText:'未识别组成'}).click()
      await expect(result).toHaveCount(2)
      await expect(page.locator('.candidate-panel')).toContainText('generation_timeout')
      await page.setViewportSize({width:390,height:840})
      await expect(groups.first()).not.toBeVisible()
      await page.locator('.composition-toggle').click()
      await groups.filter({hasText:'Fe₂O₃'}).click()
      await expect(page.locator('.composition-toggle')).toHaveAttribute('aria-expanded','false')
      await expect(page.getByLabel('候选状态')).toHaveValue('ranked')
      await expect(result).toHaveCount(10)
      await capture(page,info,'analysis-narrow')
    }
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy()
    expect(errors).toEqual([])
  })
}
