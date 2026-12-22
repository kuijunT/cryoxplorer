import type { Page } from '@playwright/test'
import { test as localTest } from './localAgent'
import { test, expect } from './session'
import { chooseMethod, closeDrawer, openDrawer } from './editor'

async function begin(page: Page, launch: string, environment = 'demo') {
  await page.goto(launch)
  await page.locator('[data-test=welcome-' + environment + ']').click()
  await page.locator('#sidebar [data-nav=new]').click()
  await page.locator('[data-test=name]').fill('NaCl 结构搜索')
  await page.locator('[data-test=formulas]').fill('NaCl')
}

test('closed drawers expose invalid fields, preflight is separate and submission is single-use', async ({ page, launch }) => {
  const posts: string[] = []
  page.on('request', request => {
    if (request.method() === 'POST' && /\/experiments(\/validate)?$/.test(request.url())) posts.push(request.url())
  })
  await begin(page, launch)
  const preview = page.locator('[data-test=next]')
  const submit = page.locator('[data-test=submit]')
  const count = page.locator('[data-test=attempts]')
  await count.press('Enter')
  await openDrawer(page, 'relaxation')
  const iterations = page.locator('[name=max_iterations]')
  await iterations.fill('0')
  await closeDrawer(page)
  await preview.click()
  await expect(iterations).toBeFocused()
  await iterations.fill('150')
  await closeDrawer(page)
  await openDrawer(page, 'resources')
  await page.locator('.resource-controls-form summary').click()
  const chunk = page.locator('[data-test=chunk]')
  await chunk.fill('0')
  await closeDrawer(page)
  await preview.click()
  await expect(chunk).toBeFocused()
  await chunk.fill('2')
  await closeDrawer(page)
  expect(posts).toEqual([])

  await page.route('**/experiments/validate', route => route.fulfill({status:400, json:{ detail:'Invalid AIRSS seed directive NFORM' }}), {times:1})
  await preview.click()
  await expect(page.locator('#control-NFORM')).toBeFocused()
  await closeDrawer(page)
  await preview.dblclick()
  await expect(submit).toBeVisible()
  await expect(page.locator('h1')).toHaveCount(1)
  await expect(page.locator('.summary')).toContainText('150')
  await page.locator('[data-test=edit]').click()
  await expect(count).toBeVisible()
  await expect(chunk).toHaveValue('2')
  await expect(iterations).toHaveValue('150')
  await expect(submit).toHaveCount(0)
  await preview.click()
  await expect(submit).toBeVisible()
  await submit.dblclick()
  await expect(page.locator('.experiment-title h1')).toHaveText('NaCl 结构搜索')
  expect(posts.filter(url => url.endsWith('/validate'))).toHaveLength(3)
  expect(posts.filter(url => url.endsWith('/experiments'))).toHaveLength(1)
})

test('a changed CPU allocation at submission reopens the budget and requires a new preview', async ({ page, launch }) => {
  await begin(page, launch)
  await openDrawer(page, 'resources')
  const cap = page.locator('[data-test=cpu-cap]')
  const preview = page.locator('[data-test=next]')
  const submit = page.locator('[data-test=submit]')
  await cap.fill('8')
  await preview.click()
  await expect(submit).toBeVisible()
  await page.route('**/api/v1/experiments', route => route.fulfill({
    status: 400, json: { detail: 'CPU budget exceeds the current allocation' },
  }), { times: 1 })
  await submit.click()
  await expect(cap).toBeFocused()
  await expect(cap).toHaveValue('8')
  await expect(submit).toHaveCount(0)
  await cap.fill('4')
  const checking = page.waitForRequest(/experiments\/validate$/)
  await preview.click()
  expect((await checking).postDataJSON().cpu_budget).toBe(4)
  await expect(submit).toBeVisible()
})

test('a changed parameter stays visible when searching from the desktop drawer', async ({page, launch}) => {
  await begin(page, launch)
  await openDrawer(page, 'generation')
  await page.locator('#control-MINSEP').fill('1.5')
  const volume = page.locator('#control-VARVOL')
  await volume.fill('41')
  await expect(page.locator('[data-test=open-generation]')).toContainText('VARVOL 41')
  await volume.press('Control+k')
  const search = page.locator('.quick-find input')
  await expect(search).toBeFocused()
  await search.fill('NaCl')
  await search.press('Enter')
  await page.getByRole('button', {name:'继续编辑'}).click()
  await expect(volume).toBeVisible()
  await expect(volume).toHaveValue('41')
  await page.keyboard.press('Escape')
  await expect(page.locator('[data-test=open-generation]')).toBeFocused()
})

test('an incomplete AIRSS edit invalidates in-flight validation even before the seed is serialized', async ({page, launch}) => {
  await begin(page, launch)
  await openDrawer(page, 'generation')
  let release!: () => void
  const paused = new Promise<void>(resolve => { release = resolve })
  await page.route('**/experiments/validate', async route => {
    const response = await route.fetch()
    await paused
    await route.fulfill({response})
  }, {times:1})
  const next = page.locator('[data-test=next]')
  const checking = page.waitForRequest(/experiments\/validate$/)
  await next.click()
  await checking
  await page.locator('#control-NFORM').fill('4-')
  release()
  await expect(next).toBeEnabled()
  await expect(page.locator('[data-test=submit]')).toHaveCount(0)
  await closeDrawer(page)
  await next.click()
  await expect(page.locator('#control-NFORM')).toBeFocused()
  await expect(page.locator('#control-NFORM')).toHaveValue('4-')
})

localTest('protect a draft on navigation, retry a failed save and recover it from the correct environment', async ({page, launch}) => {
  localTest.skip(process.platform !== 'linux' || process.env.MATCSG_STORAGE_GUI !== '1', 'Requires an isolated local agent')
  await begin(page, launch, 'local')
  await chooseMethod(page, 'pyxtal.formula')
  await openDrawer(page, 'generation')
  const units = page.locator('[data-test=param-formula_units]')
  await units.fill('6')
  await page.locator('#sidebar [data-nav=environments]').click()
  await page.route('**/environments/local/draft', route => route.fulfill({status:400, json:{detail:'Test failed save'}}), {times:1})
  const save = page.locator('[data-test=save-leave]')
  await save.click()
  await expect(page.locator('.el-dialog')).toContainText('Test failed save')
  await expect(units).toHaveValue('6')
  await save.click()
  await page.getByRole('tab', {name:'结构搜索'}).click()
  await page.getByText(/返回实验草稿.*NaCl/).click()
  await expect(page.locator('[data-test=name]')).toHaveValue('NaCl 结构搜索')
  await openDrawer(page, 'generation')
  await expect(units).toHaveValue('6')
  await expect(page.locator('[data-test=submit]')).toHaveCount(0)
})

localTest('a single parameter drawer fits every supported screen, theme and language', async ({page, launch}, info) => {
  localTest.skip(process.platform !== 'linux' || process.env.MATCSG_STORAGE_GUI !== '1', 'Requires an isolated local agent')
  localTest.setTimeout(120_000)
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await begin(page, launch, 'local')
  await expect(page.locator('.method-ready')).toBeVisible()
  await page.locator('[data-test=attempts]').fill('1000')
  const capture = async (name: string) => {
    await page.mouse.move(0, 0)
    await page.evaluate(() => {
      const active = document.activeElement
      if (active instanceof HTMLInputElement) active.blur()
      window.scrollTo(0, 0)
    })
    await page.screenshot({ path:info.outputPath(name+'.png'), animations:'disabled', fullPage:name==='workbench-narrow-dark' })
  }
  const widths = [[1440,960], [1366,768], [1280,800], [960,760], [390,844]]
  for (const [language,theme] of [['zh','light'],['zh','dark'],['en','dark'],['en','light']]) {
    if (language==='en' && theme==='dark') {
      await page.locator('.toolbar .language').click()
      await page.locator('[data-test=name]').fill('NaCl structure search')
    } else if (language!=='zh' || theme!=='light') await page.locator('.toolbar .theme-toggle').click()
    await expect(page.locator('html')).toHaveAttribute('lang',language==='zh'?'zh-CN':'en')
    await expect(page.locator('html')).toHaveAttribute('data-theme',theme)
    for (const [width,height] of widths) {
      await page.setViewportSize({width,height})
      const description = [language,theme,width].join(' ')
      const isMobile = width === 390
      const isOverlay = width < 1200
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth),description).toBe(width)
      if (width===1440 && language==='zh' && theme==='light') await capture('workbench-generation-zh')
      if (isMobile && language==='en' && theme==='dark') await capture('workbench-narrow-dark')
      for (const key of ['generation','relaxation','resources','storage'] as const) {
        await openDrawer(page, key)
        const drawer = page.locator('#parameter-drawer')
        await expect(page.locator('[data-drawer]:visible')).toHaveCount(1)
        await expect(drawer).toHaveAttribute('aria-modal', String(isOverlay))
        await expect(page.locator('.editor-layout')).toHaveJSProperty('inert',isOverlay)
        await expect(page.locator('.toolbar')).toHaveJSProperty('inert',isOverlay)
        const box = await drawer.boundingBox()
        expect(box?.width,description).toBe(isMobile ? width : 444)
        expect(box!.x + box!.width,description).toBe(width)
        expect(box!.height,description).toBe(height)
        expect(await drawer.locator('.drawer-content').evaluate(el => el.scrollWidth - el.clientWidth), description+' '+key).toBeLessThanOrEqual(1)
        const done = drawer.locator(':scope > footer button')
        await expect(done).toBeInViewport()
        if (isOverlay && key==='generation') {
          await page.keyboard.press('Shift+Tab')
          await expect(done).toBeFocused()
          await page.keyboard.press('Tab')
          await expect(page.locator('[data-test=close-drawer]')).toBeFocused()
        }
        if (key==='generation' && width===1440 && (language==='zh')===(theme==='light')) {
          await capture('workbench-parameters-'+language)
        }
        await page.keyboard.press('Escape')
        await expect(page.locator('[data-test=open-'+key+']')).toBeFocused()
      }
      await page.locator('[data-test=next]').click()
      await expect(page.locator('[data-test=review] h1')).toBeFocused()
      expect(await page.evaluate(() => document.documentElement.scrollWidth), description).toBe(width)
      await page.locator('[data-test=edit]').click()
      await expect(page.locator('.editor-title h1')).toBeFocused()
      await expect(page.locator('[data-test=attempts]')).toHaveValue('1000')
    }
    await page.setViewportSize({width:1440,height:960})
  }
  expect(errors).toEqual([])
})
