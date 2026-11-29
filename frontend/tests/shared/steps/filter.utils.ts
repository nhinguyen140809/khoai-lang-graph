import type { Page } from '@playwright/test'

import { pressDialogButton } from './dialog.utils'
import { expectRole } from './expectations.utils'

/** Opens the filters of the list on screen. */
export async function openFilters(page: Page) {
  await page.getByRole('button', { name: /^Filter/ }).click()
  await expectRole(page, 'dialog', 'Filters')
}

/** Chooses one value of the filters of the list and applies it. */
export async function applyFilter(page: Page, value: string) {
  await openFilters(page)
  await page.getByRole('dialog').getByRole('button', { name: value }).click()
  await pressDialogButton(page, 'Apply')
}
