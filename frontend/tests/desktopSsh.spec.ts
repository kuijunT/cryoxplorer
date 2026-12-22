import release from '../package.json' with { type: 'json' }
import type { Page } from '@playwright/test'
import { test, expect } from './session'

const host = { id: 'lab', kind: 'ssh', host: 'paseo-server', name: 'paseo-server' }
const caps = {
  core: 'fixture', features: [], workspace: '/test', seed: '#NFORM=1\n', cpus: 2,
  models: {}, tools: {}, profiles: [], slurm_only: false, relaxation: {}, backends: ['symmetrix'],
}

async function desktop(page: Page) {
  const settings = { environment: host.id, language: 'zh', theme: 'light', auto_connect: true, auto_reconnect: true }
  const state = {
    settings, error: '', online: true, checks: [] as {attempt: string; silent: boolean}[],
    cancelled: [] as string[], mutations: [] as string[],
  }
  await page.clock.install()
  await page.route('**/api/v1/environments', route => route.fulfill({
    json: { desktop_ssh: true, environments: [host], settings, templates: {}, version: release.version, protocol: 1 },
  }))
  await page.route('**/environments/lab/check', route => {
    const request = route.request().postDataJSON()
    state.checks.push(request)
    expect(Object.keys(request).sort()).toEqual(['attempt', 'silent'])
    if (state.error) return route.fulfill({ status: 502, json: { ssh_error: state.error } })
    state.online = true
    return route.fulfill({ json: caps })
  })
  await page.route('**/environments/lab/connection', route => route.fulfill({ json: { connected: state.online } }))
  await page.route('**/environments/lab/connection/cancel', route => {
    state.cancelled.push(route.request().postDataJSON().attempt)
    return route.fulfill({ json: null })
  })
  await page.route('**/api/v1/preferences', route => {
    Object.assign(settings, route.request().postDataJSON())
    return route.fulfill({ json: null })
  })
  page.on('request', request => {
    if (request.method() === 'POST' && !/\/(check|preferences|cancel)$/.test(request.url())) {
      state.mutations.push(request.url())
    }
  })
  return state
}

test('silent SSH reconnect keeps the draft and only refreshes reads', async ({page, launch}, info) => {
  const state = await desktop(page)
  await page.goto(launch)
  const bar = page.locator('.toolbar')
  const status = bar.locator('.environment')
  await expect(status.locator('.live')).toHaveCount(1)
  await expect(status).toHaveText('paseo-server')
  await expect(bar.locator('.ssh-action')).toHaveCount(0)
  await bar.screenshot({path:info.outputPath('connected.png')})
  await page.locator('#sidebar [data-nav=new]').click()
  const name = page.locator('[data-test=name]')
  await name.fill('Si 未提交')
  state.online = false
  await page.clock.fastForward(5100)
  await expect(status).toContainText('重新连接中')
  await expect(name).toHaveValue('Si 未提交')
  await bar.screenshot({path:info.outputPath('recovering.png')})
  await page.clock.fastForward(3000)
  await expect(status).toHaveText('paseo-server')
  await expect(name).toHaveValue('Si 未提交')
  await expect(name).toBeEditable()
  expect(state.checks.map(c => c.silent)).toEqual([true, true])
  expect(new Set(state.checks.map(c => c.attempt)).size).toBe(2)
  expect(state.mutations).toEqual([])
})

test('bounded network retries, manual login, refusal on identity change', async ({page, launch}, info) => {
  const state = await desktop(page)
  state.settings.language = 'en'
  state.settings.theme = 'dark'
  await page.setViewportSize({ width: 960, height: 680 })
  state.error = 'network'
  await page.goto(launch)
  const bar = page.locator('.toolbar')
  await expect(bar).toContainText('Reconnecting')
  for (const [index, delay] of [3000, 10000, 30000].entries()) {
    await page.clock.fastForward(delay)
    await expect.poll(() => state.checks.length).toBe(index + 2)
  }
  await expect(bar).toContainText('Disconnected')
  await page.clock.fastForward(60000)
  expect(state.checks).toHaveLength(4)
  await bar.screenshot({path:info.outputPath('disconnected.png')})
  state.error = 'authentication'
  await bar.getByText('Reconnect', { exact:true }).click()
  await expect(bar).toContainText('Login failed')
  expect(state.checks.at(-1)?.silent).toBe(false)
  await page.clock.fastForward(60000)
  expect(state.checks).toHaveLength(5)
  await bar.getByText('Details').click()
  await expect(page.getByRole('dialog')).toContainText('Check your username')
  state.error = 'host_changed'
  await page.getByRole('dialog').getByText('Sign in', {exact:true}).click()
  await expect(bar).toContainText('Verify host')
  await bar.getByText('Details').click()
  await expect(page.getByRole('dialog')).toContainText('Connection blocked')
  await expect(page.getByRole('dialog').getByText('Sign in')).toHaveCount(0)
  await page.clock.fastForward(60000)
  expect(state.checks).toHaveLength(6)
  expect(state.mutations).toEqual([])
})

test('startup requires explicit sign-in and both preferences can be disabled', async ({page, launch}) => {
  const state = await desktop(page)
  state.error = 'authentication'
  await page.goto(launch)
  const bar = page.locator('.toolbar')
  await expect(bar).toContainText('需要登录')
  await page.clock.fastForward(60000)
  expect(state.checks).toHaveLength(1)
  state.error = ''
  await bar.getByText('登录', {exact:true}).click()
  await expect(bar.locator('.live')).toHaveCount(1)
  await page.getByRole('button', {name:'设置', exact:true}).click()
  await page.getByLabel('启动时连接上次使用的服务器').uncheck()
  await expect.poll(() => state.settings.auto_connect).toBe(false)
  await page.getByLabel('网络中断后自动重新连接').uncheck()
  await expect.poll(() => state.settings.auto_reconnect).toBe(false)
  state.online = false
  await page.clock.fastForward(5100)
  await expect(bar).toContainText('已断开')
  await page.reload()
  await expect(bar).toContainText('已断开')
  await page.clock.fastForward(60000)
  expect(state.checks.map(c => c.silent)).toEqual([true,false])
})

test('cancel targets only the pending login and ignores its late reply', async ({page, launch}) => {
  const state = await desktop(page)
  let release!: () => void
  const gate = new Promise<void>(resolve => { release = resolve })
  let pending = ''
  await page.route('**/environments/lab/check', async route => {
    pending = route.request().postDataJSON().attempt
    await gate
    await route.fulfill({json:caps})
  }, { times: 1 })
  await page.goto(launch)
  await expect.poll(() => pending).toMatch(/^[a-f0-9]{32}$/)
  await page.locator('.toolbar').getByText('取消', {exact:true}).click()
  await expect.poll(() => state.cancelled).toEqual([pending])
  release()
  await page.clock.fastForward(60000)
  await expect(page.locator('.toolbar')).toContainText('已取消')
  await page.locator('.toolbar').getByText('重新连接').click()
  await expect(page.locator('.toolbar .live')).toHaveCount(1)
  expect(state.checks).toHaveLength(1)
  expect(state.checks[0].attempt).not.toEqual(pending)
})

test('first-contact wizard passes only display options and a cancellation id to discovery', async ({page, launch}) => {
  let login: Record<string, string> = {}
  let cancel: Record<string, string> = {}
  let finish!: () => void
  const pending = new Promise<void>(resolve => { finish = resolve })
  await page.route('**/api/v1/environments', route => {
    if (route.request().method() === 'POST') return route.fulfill({json:{...host,temporary:true}})
    return route.fulfill({json:{
      desktop_ssh:true, first_launch:true, settings:{language:'zh',environment:'demo'}, environments:[], templates:{},
    }})
  })
  await page.route('**/api/v1/ssh/aliases', route => route.fulfill({json:[]}))
  await page.route('**/environments/lab/discover', async route => {
    login = route.request().postDataJSON()
    await pending
    await route.fulfill({status:502,json:{ssh_error:'cancelled'}})
  })
  await page.route('**/environments/lab/connection/cancel', route => {
    cancel = route.request().postDataJSON()
    finish()
    return route.fulfill({json:null})
  })
  await page.goto(launch)
  await page.locator('.toolbar .language').click()
  await page.locator('.toolbar .theme-toggle').click()
  await page.locator('[data-test=welcome-ssh]').click()
  await page.getByPlaceholder('cluster.example.edu').fill(host.host)
  await page.locator('[data-test=discover]').click()
  await expect(page.getByText('Cancel connection')).toBeVisible()
  await expect(page.locator('input[type=password]')).toHaveCount(0)
  await page.getByText('Cancel connection').click()
  await expect(page.getByRole('alert')).toContainText('Connection cancelled')
  expect(login).toEqual({attempt:expect.stringMatching(/^[a-f0-9]{32}$/),language:'en',theme:'dark'})
  expect(cancel).toEqual({attempt:login.attempt})
})

test('a cancelled retry timer cannot silently open another connection', async ({page, launch}, info) => {
  const state = await desktop(page)
  await page.goto(launch)
  const bar = page.locator('.toolbar')
  await expect(bar.locator('.live')).toHaveCount(1)
  state.online = false
  await page.clock.fastForward(5100)
  await bar.getByText('取消', {exact:true}).click()
  await page.clock.fastForward(60000)
  await expect(bar).toContainText('已取消')
  expect(state.checks).toHaveLength(1)
  expect(state.cancelled).toHaveLength(0)
  await bar.getByText('重新连接').click()
  await expect(bar.locator('.live')).toHaveCount(1)
  await page.getByRole('button',{name:'设置',exact:true}).click()
  await page.getByLabel('网络中断后自动重新连接').uncheck()
  await expect.poll(() => state.settings.auto_reconnect).toBe(false)
  state.online = false
  await page.clock.fastForward(5100)
  await expect(bar).toContainText('已断开')
  await bar.screenshot({path:info.outputPath('disconnected-zh.png')})
})

test('a lost idle connection keeps the last visible structure and results on screen', async ({page, launch}) => {
  await page.goto(launch)
  const seeded = page.waitForResponse(r => r.url().endsWith('/api/v1/experiments') && r.request().method() === 'GET')
  await page.locator('[data-test=welcome-demo]').click()
  await expect(page.locator('.preview-caption')).toBeVisible()
  const state = await desktop(page)
  // Serve the last synchronized rows from memory so the mock transport can go offline.
  const cached = (await (await seeded).json()).map((row: {id:string}) => ({...row, environment:host.id}))
  let reads = 0
  await page.route('**/api/v1/experiments', route => route.fulfill({json:cached}))
  await page.route('**/api/v1/experiments/*/status', route => {
    reads++
    const uid = route.request().url().split('/').at(-2)
    return route.fulfill({json:cached.find((row: {id:string}) => row.id === uid)})
  })
  await page.reload()
  const status = page.locator('.toolbar .environment')
  const preview = page.locator('.preview-caption')
  await expect(status.locator('.live')).toHaveCount(1)
  await expect.poll(() => reads).toBeGreaterThan(0)
  await expect(preview).toBeVisible()
  await expect(page.locator('.screen-head .refresh')).toBeEnabled()
  const previousReads = reads
  const caption = await preview.innerText()
  const rows = await page.locator('.run-table tbody tr').count()
  expect(rows).toBeGreaterThan(0)
  state.online = false
  await page.clock.fastForward(5100)
  await expect(status).toContainText('重新连接中')
  await expect(preview).toBeVisible({timeout:1000})
  expect(await preview.innerText()).toEqual(caption)
  await expect(page.locator('.run-table tbody tr')).toHaveCount(rows)
  await page.clock.fastForward(3000)
  await expect(status.locator('.live')).toHaveCount(1)
  await expect.poll(() => reads).toBeGreaterThan(previousReads)
  await expect(page.locator('.screen-head .refresh')).toBeEnabled()
  await expect(preview).toBeVisible()
  expect(state.mutations).toEqual([])

  await page.locator('.run-title').filter({hasText:'NaCl'}).click()
  const analysis = page.getByRole('tab',{name:'结果分析'})
  await analysis.click()
  await page.locator('.composition-list button').filter({hasText:'NaCl'}).click()
  const candidate = page.locator('.candidate-panel tbody tr').nth(2)
  const identifier = await candidate.locator('b').innerText()
  await candidate.press('Enter')
  const selected = page.locator('.candidate-panel tr.selected b')
  await expect(selected).toHaveText(identifier)
  const beforeReconnect = reads
  state.online = false
  await page.clock.fastForward(5100)
  await expect(status).toContainText('重新连接中')
  await expect(selected).toHaveText(identifier)
  await page.clock.fastForward(3000)
  await expect(status.locator('.live')).toHaveCount(1)
  await expect.poll(() => reads).toBeGreaterThan(beforeReconnect)
  await expect(analysis).toHaveAttribute('aria-selected','true')
  await expect(selected).toHaveText(identifier)
  expect(state.mutations.filter(url=>!url.endsWith('/view'))).toEqual([])
})
