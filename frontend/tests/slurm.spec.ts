import release from '../package.json' with { type: 'json' }
import type { Page } from '@playwright/test'
import { expect, test } from './session'
import { chooseMethod, openDrawer } from './editor'

test.skip(process.platform !== 'linux', 'Linux welcome entry uses a simulated agent')

const ids = ['normal', 'gpu', 'extra']
const inventory = {
  default_partition:'normal', default_account:'project', accounts:['project','lab'], warnings:[] as string[],
  partitions:[
    {name:ids[0],state:'up',nodes:13,gpu_nodes:3,max_gpus:1,gpus:{'4080':1,a4500:1},accounts:['project']},
    {name:ids[1],state:'up',nodes:5,gpu_nodes:5,max_gpus:8,gpus:{'5090':8,'4090':4,a5000:2,a5000nvlink:2,a6000:2,pro6000:1},accounts:['project','lab']},
    {name:ids[2],state:'up',nodes:2,gpu_nodes:2,max_gpus:8,gpus:{'5090':8},accounts:['lab']},
  ],
}

async function simulate(page:Page, withModel = false) {
  const events = { reads:0, checks:0, calls:[] as any[], submissions:0, fail:false }
  const caps = {
    features:['node_resources','slurm_resources','generator_forms','diagnostics','cpu_budget','composition_layout','auto_optimize'],
    workspace:'~/workspace', directory:'~/matcsg-envs/workbench', core:release.version,python:'3.12',seed:'#NFORM=1\n',cpus:8,
    models:withModel?{Fixture:true}:{},tools:{srun:true,sbatch:true,squeue:true},packages:{},profiles:[],slurm_only:true,relaxation:{},backends:['symmetrix'],
  }
  const adapter = {group:'generators',component:'mattergen',key:'adapter',profile:'MatterGen-01',action:'diagnose',required:true,state:'unknown'}
  const gpu = {group:'gpu',component:'gpu',key:'nvidia-smi',action:'probe',required:true,state:'unknown'}
  const profile = { name:'MatterGen-01', generator:'mattergen', kind:'task', mode:'unconditional', parameters:{},
    available:true, runtime:{device:'cuda',omp_threads:1,mkl_threads:1},tasks:[{task_id:'test',generation_mode:'unconditional',conditions:{}}] }
  await page.route('**/environments/local/check', r=>r.fulfill({json:caps}))
  await page.route('**/formulas/validate', r=>r.fulfill({json:['Si']}))
  await page.route('**/environments/local/slurm-resources*', r=>{
    events.reads++
    return events.fail ? r.fulfill({status:502,json:{detail:'offline'}}) : r.fulfill({json:inventory})
  })
  await page.route('**/environments/local/resources', r=>r.fulfill({json:{host:'login',cores:8, cpu_limit:8,gpus:[],timestamp:1}}))
  await page.route('**/environments/local/generators', r=>r.fulfill({json:{
    generators:{airss:{modes:['formula'],devices:['cpu'],parameters:{}},mattergen:{modes:['unconditional'],devices:['cuda'],external:true,parameters:{}}},
    profiles:[profile],
  }}))
  await page.route('**/environments/local/registrations', r=>r.fulfill({json:{entries:[],interpreters:[]}}))
  await page.route('**/environments/local/draft', r=>r.fulfill({json:null}))
  await page.route('**/environments/local/diagnostics', r=>{
    const data = r.request().postDataJSON()
    const external = data.target.generator==='mattergen' && data.target.operation!=='replay'
    if(data.deep) events.checks++
    return r.fulfill({json:{node:'login',timestamp:'2026-01-02T12:00:00Z',deep:data.deep,checks:external ?
      [{...adapter,state:data.deep?'ready':'unknown'},gpu,
      {group:'slurm',component:'slurm',key:'sbatch',value:'~/bin/sbatch',required:true,state:'ready'}] : []}})
  })
  await page.route('**/environments/local/probe', r=>{
    events.calls.push(r.request().postDataJSON())
    return r.fulfill({json:{node:'compute-01',job:'123',visible_gpus:1,checks:[{...gpu,action:'install',state:'ready',value:'~/bin/nvidia-smi'}]}})
  })
  await page.route('**/api/v1/experiments', r=>{
    if (r.request().method()==='POST') events.submissions++
    return r.fulfill({json:[]})
  })
  return events
}

async function enter(page:Page, launch:string) {
  const events = await simulate(page)
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await page.getByRole('button', {name:'计算环境',exact:true}).first().click()
  await page.getByRole('tab',{name:'结构搜索'}).click()
  await page.getByText('按任务检查',{exact:true}).click()
  await page.locator('[data-test=target-generator]').selectOption('mattergen')
  await expect(page.locator('[data-test=slurm-selector] select').first()).toHaveValue('gpu')
  return events
}

test('read resources, verify the connector and explicitly probe only the selected GPU',async({page,launch},info)=>{
  await page.setViewportSize({width:1500,height:1190})
  const events = await enter(page,launch)
  const form = page.locator('[data-test=slurm-selector]')
  const setup = page.locator('[data-test=environment-checks]')
  const type = form.getByLabel('GPU 型号')
  const quantity = form.getByLabel('GPU 数量')
  await expect(form.getByLabel('账户')).toHaveValue('project')
  await expect(setup).toContainText('尚未检查生成器连接')
  await expect(setup).toContainText('GPU 需要在计算节点验证')
  await expect(type).toHaveValue('')
  await expect(quantity).toHaveValue('1')
  await expect(type.locator('option')).toHaveText(['不限型号','4090','5090','A5000','A5000NVLink','A6000','PRO6000'])
  await setup.getByRole('button',{name:'检查软件与依赖'}).first().click()
  await expect(setup).toContainText('软件与依赖检查完成')
  expect(events.checks).toBe(1)
  expect(events.calls).toHaveLength(0)
  await setup.getByText('选择检查资源').click()
  await expect(form.getByLabel('分区')).toBeFocused()
  await setup.screenshot({path:info.outputPath('slurm-check-zh.png'),animations:'disabled'})
  await type.selectOption('a5000nvlink')
  await expect(quantity.locator('option')).toHaveCount(2)
  await quantity.selectOption('2')
  await expect(setup).toContainText('2 张 GPU')
  await form.getByText('刷新资源').click()
  await expect(type).toHaveValue('a5000nvlink')
  expect(events.reads).toBe(2)
  const probe = setup.getByRole('button',{name:'申请并检查计算节点'})
  page.once('dialog', async d=>{
    expect(d.message()).toContain('A5000NVLink · 2 张')
    expect(d.message()).toContain('gpu:a5000nvlink:2')
    await d.dismiss()
  })
  await probe.click()
  expect(events.calls).toHaveLength(0)
  await quantity.selectOption('1')
  page.once('dialog',d=>d.accept())
  await probe.click()
  const summary = page.locator('[data-test=node-check-result]')
  await expect(summary).toContainText('compute-01')
  await expect(setup).not.toContainText('GPU 需要在计算节点验证')
  expect(events.calls).toHaveLength(1)
  expect(events.calls[0].slurm).toEqual({partition:'gpu',account:'project',gres:'gpu:a5000nvlink:1'})
  expect(events.calls[0].target.gres).toBe('gpu:a5000nvlink:1')
  await form.getByLabel('分区').selectOption('extra')
  await expect(summary).toHaveCount(0)
  await expect(form.getByLabel('账户')).toHaveValue('lab')
  await expect(probe).toBeDisabled()
  await type.selectOption('5090')
  await expect(probe).toBeEnabled()
  await page.locator('[data-test=target-generator]').selectOption('airss')
  await expect(type).toHaveCount(0)
  await expect(form.getByLabel('分区')).toHaveValue('normal')
  await page.locator('[data-test=target-generator]').selectOption('mattergen')
  await expect(type).toHaveValue('5090')
  await expect(form.getByLabel('分区')).toHaveValue('extra')
  await setup.getByRole('button',{name:'准备单样本试算'}).click()
  await openDrawer(page, 'resources')
  await expect(form.getByLabel('分区')).toHaveValue('extra')
  await expect(type).toHaveValue('5090')
  expect(events.submissions).toBe(0)
})

test('store defaults independently, use them in an experiment and preserve manual flags when refresh fails',async({page,launch},info)=>{
  await page.setViewportSize({width:1600,height:1180})
  const events = await simulate(page)
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await page.getByRole('button',{name:'计算环境',exact:true}).first().click()
  await page.locator('summary').filter({hasText:'默认执行方式与 Slurm 配额'}).click()
  const form = page.locator('[data-test=slurm-selector]')
  const defaults = page.locator('[data-test=execution-defaults]')
  await expect(form.getByLabel('分区')).toHaveValue('normal')
  await form.getByLabel('每任务 CPU 数').fill('2')
  await defaults.getByRole('button',{name:'GPU 任务'}).click()
  await form.getByLabel('账户').selectOption('lab')
  await form.getByLabel('GPU 型号').selectOption('5090')
  await form.getByLabel('每任务 CPU 数').fill('4')
  await form.getByLabel('分区').selectOption('normal')
  await defaults.getByRole('button',{name:'CPU 任务'}).click()
  await expect(defaults.getByRole('button',{name:'保存默认配置'})).toBeDisabled()
  await defaults.getByRole('button',{name:'GPU 任务'}).click()
  await form.getByLabel('分区').selectOption('gpu')
  await form.getByLabel('账户').selectOption('lab')
  await defaults.screenshot({path:info.outputPath('slurm-defaults-zh.png'),animations:'disabled'})
  const saved = page.waitForResponse(r=>r.url().endsWith('/defaults'))
  await defaults.getByRole('button',{name:'保存默认配置'}).click()
  expect((await (await saved).json()).defaults).toEqual({
    execution:'slurm',slurm:{partition:'normal',account:'project',cpus_per_task:2},
    gpu_slurm:{partition:'gpu',account:'lab',gres:'gpu:5090:1',cpus_per_task:4},
  })
  await page.reload()
  await page.locator('#sidebar [data-nav=new]').first().click()
  await page.locator('[data-test=name]').fill('模型采样')
  await chooseMethod(page, 'mattergen.unconditional')
  await page.locator('[data-test=profile]').selectOption('MatterGen-01')
  await openDrawer(page, 'resources')
  await expect(form.getByLabel('GPU 型号')).toHaveValue('5090')
  await expect(form.getByLabel('账户')).toHaveValue('lab')
  await expect(form.getByLabel('每任务 CPU 数')).toHaveValue('4')
  await form.screenshot({path:info.outputPath('slurm-experiment-zh.png'),animations:'disabled'})
  await form.getByText('高级手动填写').click()
  const raw = form.getByLabel('GPU 型号与数量')
  await raw.fill('gpu:a5000:1,license:2')
  await expect(form).toContainText('当前手动配置无法用列表表示')
  await expect(form.getByText('从列表选择')).toHaveCount(0)
  events.fail=true
  await form.getByText('刷新资源').click()
  await expect(form).toContainText('未能读取分区列表')
  await expect(raw).toHaveValue('gpu:a5000:1,license:2')
  events.fail=false
  await form.getByText('刷新资源').click()
  await expect(raw).toHaveValue('gpu:a5000:1,license:2')
  await raw.fill('gpu:5090:1')
  await form.getByText('从列表选择').click()
  await expect(form.getByLabel('GPU 型号')).toHaveValue('5090')
  expect(events.calls).toHaveLength(0)
  expect(events.submissions).toBe(0)
})

test('keyboard selection and narrow English dark mode', async({page,launch},info)=>{
  await enter(page,launch)
  await page.locator('.toolbar .language').click()
  await page.locator('.toolbar .theme-toggle').click()
  await page.setViewportSize({width:390,height:1100})
  const form = page.locator('[data-test=slurm-selector]')
  const type = form.getByLabel('GPU model',{exact:true})
  await type.focus()
  await type.press('ArrowDown')
  await expect(type).toHaveValue('4090')
  await expect(form.getByLabel('GPU count')).toBeVisible()
  expect(await form.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBeTruthy()
  await form.screenshot({path:info.outputPath('slurm-mobile-en.png'),animations:'disabled'})
})

test('CUDA and automatic optimization send the same typed request as a confirmed node check', async({page,launch})=>{
  const events = await simulate(page,true)
  await page.route('**/experiments/validate',r=>r.fulfill({json:{
    systems:['Si'], normalized:[], generator:'airss', preview:'verified', attempts:10,
    resources:{threads:1,uses_cuda:true,concurrent:1,cpus_per_task:1,gpus_per_task:1},
  }}))
  await page.goto(launch)
  await page.locator('[data-test=welcome-local]').click()
  await page.locator('#sidebar [data-nav=new]').first().click()
  await page.locator('[data-test=name]').fill('Si')
  const next = page.locator('[data-test=next]')
  await page.locator('[data-test=formulas]').fill('Si')
  await openDrawer(page, 'resources')
  const form = page.locator('[data-test=slurm-selector]')
  await expect(form.getByLabel('分区')).toHaveValue('normal')
  await openDrawer(page, 'relaxation')
  await page.getByLabel('计算设备').selectOption('cuda')
  await openDrawer(page, 'resources')
  await expect(form.getByLabel('分区')).toHaveValue('gpu')
  await form.getByLabel('GPU 数量').selectOption('2')
  await page.locator('[data-test=mode-auto]').click()
  await expect(form.getByLabel('GPU 数量')).toBeDisabled()
  await expect(form.getByLabel('GPU 数量')).toHaveValue('1')
  await expect(form).toContainText('自动计算需要指定显卡型号')
  await expect(next).toBeDisabled()
  await form.getByLabel('GPU 型号').selectOption('a5000')
  await page.locator('[data-test=mode-manual]').click()
  await expect(form.getByLabel('GPU 数量')).toHaveValue('2')
  await openDrawer(page, 'relaxation')
  await page.getByLabel('计算设备').selectOption('cpu')
  await openDrawer(page, 'resources')
  await expect(form.getByLabel('GPU 型号')).toHaveCount(0)
  await openDrawer(page, 'relaxation')
  await page.getByLabel('计算设备').selectOption('cuda')
  await openDrawer(page, 'resources')
  await page.locator('[data-test=mode-auto]').click()
  const flags = {partition:'gpu', account:'project', gres:'gpu:a5000:1'}
  page.once('dialog',d=>d.accept())
  await page.getByRole('button',{name:'申请并检查计算节点'}).click()
  await expect(page.getByText(/compute-01 · 123/)).toBeVisible()
  expect(events.calls[0].slurm).toEqual(flags)
  const validate = page.waitForRequest('**/experiments/validate')
  await next.click()
  const request = (await validate).postDataJSON()
  expect(request.settings.slurm).toEqual(flags)
  expect(request.settings.optimization).toEqual({cpu_budget:1,gpu_budget:1})
  expect(events.submissions).toBe(0)
})

test('first SSH connection uses the shared selector and refreshes the inventory on reconnect', async({page,launch})=>{
  const node = {host:'login',python:'3.12',timestamp:1,os:'Linux',cores:16, disk_path:'~/workspace',gpus:[],slurm:true}
  const caps = {features:['node_resources','slurm_resources'],tools:{sbatch:true,squeue:true},profiles:[],
    packages:{},models:{},python:'3.12',slurm_only:true,cpus:16,relaxation:{},backends:['symmetrix']}
  let reads = 0
  await page.route('**/ssh/aliases', r=>r.fulfill({json:['lab']}))
  await page.route('**/environments/*/discover', r=>r.fulfill({json:{node,environments:['~/matcsg-envs/workbench']}}))
  await page.route('**/environments/*/resources', r=>r.fulfill({json:node}))
  await page.route('**/environments/*/check', r=>r.fulfill({json:caps}))
  await page.route('**/environments/*/slurm-resources*',r=>{
    reads++
    return r.fulfill({json:inventory})
  })
  await page.goto(launch)
  await page.locator('.toolbar .language').click()
  await page.locator('[data-test=welcome-ssh]').click()
  await page.getByLabel('Use an SSH alias').selectOption('lab')
  await page.getByLabel('Connection name').fill('Lab')
  await page.locator('[data-test=discover]').click()
  await page.locator('[data-test=use-environment]').click()
  const wizard = page.locator('[data-test=execution-defaults]')
  await expect(wizard.getByLabel('Partition',{exact:true})).toHaveValue('normal')
  await wizard.getByRole('button',{name:'GPU tasks'}).click()
  await wizard.getByLabel('GPU model',{exact:true}).selectOption('pro6000')
  const save = page.waitForRequest('**/defaults')
  await wizard.getByRole('button',{name:'Save and open workspace'}).click()
  expect((await save).postDataJSON().gpu_slurm.gres).toBe('gpu:pro6000:1')
  await expect(page.locator('.toolbar .environment')).toHaveText('Lab')
  expect(reads).toBe(1)
  await page.reload()
  await page.getByRole('button',{name:'Reconnect',exact:true}).click()
  await expect.poll(()=>reads).toBe(2)
})

test('unavailable accounts and CPU-only partitions are explicit and allow manual fallback',async({page,launch})=>{
  await enter(page,launch)
  const form = page.locator('[data-test=slurm-selector]')
  await page.route('**/environments/local/slurm-resources*',r=>r.fulfill({json:{
    partitions:[{...inventory.partitions[0],gpu_nodes:0,max_gpus:0,gpus:{},accounts:null}],
    default_partition:'normal',accounts:[],default_account:null,warnings:['accounts','default_account'],
  }}))
  await form.getByText('刷新资源').click()
  await expect(form).toContainText('未能完整读取账户列表')
  await expect(form).toContainText('均未提供 GPU')
  await expect(page.getByRole('button',{name:'申请并检查计算节点'})).toBeDisabled()
  await form.getByText('高级手动填写').click()
  await form.getByLabel('账户').fill('alternate')
  await form.getByLabel('分区').fill('accelerators')
  await expect(page.getByRole('button',{name:'申请并检查计算节点'})).toBeEnabled()
})

test('a late node report is discarded after a selection changed and was changed back', async({page,launch})=>{
  await enter(page,launch)
  let finish!:()=>void
  const wait = new Promise<void>(resolve=>{finish=resolve})
  await page.route('**/environments/local/probe',async r=>{
    await wait
    await r.fulfill({json:{job:'001',node:'stale',visible_gpus:1,checks:[]}})
  })
  const pending = page.waitForRequest('**/environments/local/probe')
  page.once('dialog',d=>d.accept())
  await page.getByRole('button',{name:'申请并检查计算节点'}).click()
  await pending
  const choices = page.locator('[data-test=slurm-selector]').getByLabel('账户')
  await choices.selectOption('lab')
  await choices.selectOption('project')
  finish()
  await expect(page.getByRole('button',{name:'申请并检查计算节点'})).toBeEnabled()
  await expect(page.locator('[data-test=node-check-result]')).toHaveCount(0)
})
