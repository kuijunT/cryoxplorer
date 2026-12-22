import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { test, expect } from './session'
import { chooseMethod, openDrawer } from './editor'
import type { Conditions } from '../src/api/types'

test.skip(process.env.MATCSG_REAL_GENERATORS !== '1' || !process.env.MATCSG_AGENT_CONFIG,
  'Requires a disposable local agent and one allocated GPU with the official profiles')

const cases: [string, string, Conditions, number][] = [
  ['pyxtal.formula', 'rocksalt', {}, 1],
  ['mattergen.property', 'dft_band_gap', { dft_band_gap:2 }, 1],
  ['crystalflow.property', 'CSP-mp-calypso-60', { formula:'Si3O6', pressure:10 }, 1],
  ['mattergen.unconditional', 'mattergen_base', {}, 1],
  ['mattergen.unconditional', 'mp_20_base', {}, 1],
  ['mattergen.chemical_system', 'chemical_system', { elements:['Li','O'] }, 2],
  ['mattergen.property', 'space_group', { space_group:225 }, 1],
  ['mattergen.property', 'dft_mag_density', { dft_mag_density:0.15 }, 1],
  ['mattergen.property', 'ml_bulk_modulus', { ml_bulk_modulus:200 }, 1],
  ['mattergen.property', 'chemical_system_energy_above_hull', { elements:['Li','O'],energy_above_hull:0.05 }, 2],
  ['mattergen.property', 'dft_mag_density_hhi_score', { dft_mag_density:0.15,hhi_score:1000 }, 1],
  ['crystalflow.formula', 'CSP-mp-20', { formula:'Na4Cl4' }, 2],
  ['crystalflow.unconditional', 'DNG-mp-20', {}, 1],
  ['crystalflow.property', 'DNG-mp-20-Ef', { formation_energy_per_atom:-2 }, 2],
]

for (const [method,model,conditions,count] of cases) {
  test('real generation, files and structure viewer · ' + model, async ({page,launch}, info) => {
    test.setTimeout(600_000)
    const errors: string[] = []
    page.on('pageerror', error => errors.push(error.message))
    page.on('response', async response => {
      if (response.status() >= 400) console.log(response.status(), response.url(), await response.text().catch(()=>''))
    })
    await page.goto(launch)
    await page.locator('[data-test=welcome-local]').click()
    await page.locator('.toolbar .language').click()
    await expect(page.locator('.toolbar .environment')).toHaveText('Linux', {timeout:30_000})
    await page.locator('#sidebar [data-nav=new]').click()
    const next = page.locator('[data-test=next]')
    await page.locator('[data-test=name]').fill('GUI ' + model)
    await chooseMethod(page, method)
    const deep = model !== 'rocksalt'
    const property = method.endsWith('.property')
    const record = model === 'dft_band_gap' || model === 'CSP-mp-calypso-60'
    if (property || method === 'mattergen.unconditional') {
      await page.locator('[data-test=target-model]').selectOption(model)
    }
    await openDrawer(page, 'generation')
    await page.locator('.parameter-more summary').click()
    if (deep) {
      await expect(page.locator('[data-test=profile]')).not.toHaveValue('')
      await page.locator('[data-test=task-id]').fill('probe')
      for (const [key, value] of Object.entries(conditions)) {
        const selector = property ? 'target-' + key : 'task-input'
        await page.locator('[data-test=' + selector + ']').fill(Array.isArray(value) ? value.join(' ') : String(value))
      }
      if (model === 'CSP-mp-calypso-60') {
        await page.locator('[data-test=param-step_lr]').fill('0.01')
        await expect(page.locator('[data-test=param-ode_steps]')).toBeDisabled()
      }
      if (model === 'DNG-mp-20-Ef') {
        await expect(page.locator('[data-test=param-anneal_type]')).toBeDisabled()
        await page.locator('[data-test=param-guide_factor]').fill('1.2')
        await page.locator('[data-test=param-anneal_type]').check()
        await page.locator('[data-test=param-anneal_slope]').fill('1')
        await page.locator('[data-test=param-dataset]').selectOption('alex_mp_20')
      }
      if (model === 'mp_20_base') {
        await page.locator('[data-test=param-position_max_step_size]').fill('1000')
        await page.locator('[data-test=param-cell_max_step_size]').fill('5000')
      }
      if (record) await page.locator('[data-test=param-record_trajectories]').check()
    } else {
      await page.locator('[data-test=formulas]').fill('NaCl')
      const hall = page.locator('[data-test=param-hall_number]')
      await hall.selectOption('523')
      await page.locator('[data-test=param-lattice]').check()
      await expect(page.locator('[data-test=param-factor]')).toBeDisabled()
      for (const [element,label] of [['Na','4a'],['Cl','4b']]) {
        await page.locator('[data-test=add-site]').click()
        await page.locator('[data-test=site-element]').last().fill(element)
        await page.locator('[data-test=site-wyckoff]').last().selectOption(label)
      }
      await page.locator('[data-test=site-coords]').first().check()
      await page.locator('[data-test=add-distance]').click()
      await page.locator('[data-test=pair-0]').fill('Na')
      await page.locator('[data-test=pair-1]').fill('Cl')
    }
    await page.locator('[data-test=attempts]').fill(String(count))
    await page.screenshot({path:info.outputPath('form.png'),fullPage:true})
    const preview = page.waitForResponse(/experiments\/validate$/, {timeout:60_000})
    await next.click()
    const checked = await preview
    expect(checked.ok(), await checked.text()).toBeTruthy()
    if (property) await expect(page.locator('[data-test=target-summary]')).toContainText('not been evaluated')
    const submit = page.waitForResponse(r => r.url().endsWith('/experiments') && r.request().method()==='POST', {timeout:60_000})
    await page.locator('[data-test=submit]').click()
    const result = await submit
    const run = await result.json()
    expect(result.ok(), run.detail).toBeTruthy()
    console.log('Managed run', model, run.id, run.run_dir)
    expect(run.settings.options.num_structures).toBe(count)
    const form = run.settings.generation
    expect(form).toEqual(checked.request().postDataJSON().settings.generation)
    if (deep) {
      expect(form.model_id).toBe(model)
      expect(form.tasks[0].conditions).toEqual(conditions)
      expect(form.parameters.record_trajectories).toBe(record)
    } else {
      expect(form.parameters).not.toHaveProperty('factor')
      expect(form.parameters.sites.Na[0]).toEqual({wyckoff:'4a',coords:[0,0,0]})
    }
    const badge = page.locator('.detail-head .badge')
    await expect(badge).toHaveText(/Completed|Failed|Stopped/, {timeout:450_000})
    await expect(badge).toHaveText('Completed')
    if (property) await expect(page.locator('[data-test=target-summary]')).toContainText(model)
    await page.getByRole('tab',{name:'Data & files'}).click()
    const dialog = page.locator('.file-dialog')
    if (record) {
      await page.locator('[data-test=trajectory-files]').click()
      const saved = page.waitForEvent('download')
      await dialog.getByRole('button',{name:'Download',exact:true}).first().click()
      const download = await saved
      const file = await readFile(await download.path())
      expect(download.suggestedFilename()).toBe('sample-000001.extxyz')
      expect(file).toEqual(await readFile(join(run.run_dir,'probe/generation-trajectories',download.suggestedFilename())))
      expect(file.toString().match(/Lattice=/g)?.length).toBeGreaterThan(1)
      await dialog.locator('.file-trail button').first().click()
    } else await page.locator('[data-test=browse-files]').click()
    await dialog.getByRole('button',{name:/Structures/}).click()
    if (deep) {
      await dialog.getByRole('button',{name:'tasks',exact:true}).click()
      await dialog.getByRole('button',{name:'probe',exact:true}).click()
      const folder = dialog.locator('tbody td:first-child button').first()
      await expect(folder).toHaveText(/^[A-Z]/)
      await folder.click()
    } else await dialog.getByRole('button',{name:'NaCl',exact:true}).click()
    await dialog.getByRole('button',{name:'generation',exact:true}).click()
    await dialog.getByRole('button',{name:'3D',exact:true}).first().click()
    await expect(dialog.locator('.canvas canvas')).toHaveCount(1)
    await page.screenshot({path:info.outputPath('structure.png')})
    expect(errors).toEqual([])
  })
}
