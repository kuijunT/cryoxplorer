import { test, expect } from './session'

test.skip(process.env.MATCSG_UI_SCALE !== '1', 'Opt in to generating 100,000 offline sample records')

test('create 100 systems, switch groups, filter enthalpy and page 100,000 demo records', async ({ page, launch }) => {
  test.setTimeout(240_000)
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', line => {
    if (/WebGL: INVALID|too many active WebGL/i.test(line.text())) errors.push(line.text())
  })
  const left = 'Li Na K Rb Cs Ag Cu Mg Ca Zn'.split(' ')
  const right = 'F Cl Br I O S Se Te N P'.split(' ')
  const systems = left.flatMap(a => right.map(b => a + b))
  await page.goto(launch)
  await page.locator('[data-test=welcome-demo]').click()
  await page.locator('.toolbar .language').click()
  await page.locator('#sidebar [data-nav=new]').click()
  const next = page.locator('[data-test=next]')
  await page.locator('[data-test=name]').fill('Demo scale')
  await page.locator('[data-test=formulas]').fill(systems.join('\n'))
  await page.locator('[data-test=attempts]').fill('1000')
  await next.click()
  await expect(page.locator('[data-test=budget]')).toContainText('100,000')
  await expect(page.locator('[data-test=budget] .systems')).toContainText(systems.at(-1)!)
  const start = Date.now()
  await page.locator('[data-test=submit]').click()
  const selected = page.locator('.page-detail')
  await expect(selected).toContainText('Demo scale')
  const refresh = page.getByRole('button', { name: 'Refresh', exact: true })
  for (let i = 0; i < 8; i++) {
    if (await selected.locator('.detail-head .badge').innerText() === 'Completed') break
    await refresh.click()
    await expect(refresh).toBeEnabled({ timeout: 40_000 })
  }
  await expect(selected).toContainText('100,000 / 100,000')
  console.log('Wall time including simulation, indexing and UI updates (ms)', Date.now() - start)
  await page.getByRole('tab',{name:'Analysis'}).click()
  const groups = page.locator('.composition-list button')
  const rows = page.locator('.limited tbody tr')
  await expect(groups).toHaveCount(12)
  await expect(page.locator('.group-pages')).toContainText('1 / 9')
  await expect(rows).toHaveCount(10)
  await page.getByLabel('Top N').fill('250')
  await expect(rows).toHaveCount(100)
  const times = []
  let currentPage = 0
  for (const i of [3, 12, 27, 40, 56, 61, 75, 83, 93, 99]) {
    while (currentPage < Math.floor(i / 12)) {
      await page.getByRole('button',{name:'Next compositions'}).click()
      currentPage++
    }
    const row = groups.nth(i%12)
    const name = await row.locator('span').innerText()
    const before = Date.now()
    await row.click()
    await expect(rows.first().locator('b')).toContainText(name + '-')
    times.push(Date.now() - before)
  }
  const startPage = Date.now()
  await page.locator('.limited + .filters button').last().click()
  await expect(rows.first().locator('td').nth(1)).toHaveText('101')
  const pageTime = Date.now() - startPage
  const startFilter = Date.now()
  await page.getByLabel('ΔH').fill('0')
  await expect(rows.first().locator('td').nth(1)).toHaveText('1')
  await expect(rows).toHaveCount(1)
  const filterTime = Date.now() - startFilter
  console.log('Wall time (ms)', JSON.stringify({ switch: times, page: pageTime, filter: filterTime }))
  expect(errors).toEqual([])
})
