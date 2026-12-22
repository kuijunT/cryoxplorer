import type { Page } from '@playwright/test'
import { expect } from '@playwright/test'

/** Exercise the actual menu and drawer controls, including the mobile overlay. */
export async function chooseMethod(page: Page, key: string) {
  const menu = page.locator('[data-test=method-picker]')
  if (await menu.getAttribute('aria-expanded') !== 'true') await menu.click()
  await page.locator('[data-test="method-' + key + '"]').click()
  await expect(menu).toHaveAttribute('aria-expanded', 'false')
}

export async function openDrawer(page: Page, key: 'generation' | 'relaxation' | 'resources' | 'storage') {
  const button = page.locator('[data-test=open-' + key + ']')
  if (await button.getAttribute('aria-expanded') !== 'true') {
    if (await page.locator('.drawer-scrim').isVisible()) await closeDrawer(page)
    await button.click()
  }
  await expect(page.locator('[data-drawer=' + key + ']')).toBeVisible()
}

export async function closeDrawer(page: Page) {
  await page.locator('[data-test=close-drawer]').click()
  await expect(page.locator('#parameter-drawer')).toBeHidden()
}
