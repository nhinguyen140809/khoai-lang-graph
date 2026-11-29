import type { Page } from '@playwright/test'

import { projectIds } from '../../../src/mocks/shared/db/mock-ids.constants'
import type { UserSteps } from '../../shared/steps'
import { screenshots } from '../screenshot.utils'

const mentor = `/projects/${projectIds.mentor}/activity`

async function openProjectMenu(page: Page, user: UserSteps) {
  await page.getByRole('navigation', { name: 'breadcrumb' }).getByRole('button').click()
  await user.expectRole('menu')
}

async function openCommandPalette(user: UserSteps) {
  await user.pressButton('Search or run a command')
  await user.expectRole('dialog', 'Command palette')
}

screenshots('Project', (shot) => {
  // The states of the status of a project differ in the status bar only.
  const statusShot = (
    name: string,
    address: string,
    ready: string | { role: 'progressbar' | 'link'; name: string | RegExp },
  ) => {
    shot(`Status: ${name}`, async ({ page, user, shoot }) => {
      await page.goto(address)

      if (typeof ready === 'string') await user.expectText(ready)
      else await user.expectRole(ready.role, ready.name)
      await shoot({ part: page.getByRole('contentinfo') })
    })
  }

  shot.at('Frame of the mentor platform', mentor)

  shot('Project menu', async ({ page, user, shoot }) => {
    await page.goto(mentor)

    await openProjectMenu(page, user)
    await shoot()
  })

  shot('Project menu while the project loads', async ({ page, user, shoot }) => {
    await page.goto(`${mentor}?mock-project=loading`)

    await openProjectMenu(page, user)
    await shoot()
  })

  shot('Project menu when the project fails to load', async ({ page, user, shoot }) => {
    await page.goto(`${mentor}?mock-project=error`)

    await openProjectMenu(page, user)
    await user.expectRole('menuitem', 'Load the project again')
    await shoot()
  })

  shot('Project menu while the projects load', async ({ page, user, shoot }) => {
    await page.goto(`${mentor}?mock-projects=loading`)

    await openProjectMenu(page, user)
    await shoot()
  })

  shot('Project menu when the projects fail to load', async ({ page, user, shoot }) => {
    await page.goto(`${mentor}?mock-projects=error`)

    await openProjectMenu(page, user)
    await user.expectRole('menuitem', /Failed to load projects/)
    await shoot()
  })

  shot('Command palette', async ({ page, user, shoot }) => {
    await page.goto(mentor)

    await openCommandPalette(user)
    await shoot()
  })

  shot('Command palette with a search', async ({ page, user, shoot }) => {
    await page.goto(mentor)

    await openCommandPalette(user)
    await user.typeText('project')
    await shoot()
  })

  shot('Command palette while the projects load', async ({ page, user, shoot }) => {
    await page.goto(`${mentor}?mock-projects=loading`)

    await openCommandPalette(user)
    await shoot()
  })

  shot('Command palette when the projects fail to load', async ({ page, user, shoot }) => {
    await page.goto(`${mentor}?mock-projects=error`)

    await openCommandPalette(user)
    await user.expectRole('option', /Failed to load projects/)
    await shoot()
  })

  shot('Notifications', async ({ page, user, shoot }) => {
    await page.goto(mentor)

    await user.pressButton('Notifications')
    await user.expectText('Nothing new.')
    await shoot()
  })

  shot.at('Project not found', '/projects/missing/activity')

  shot('Rename project from the project menu', async ({ page, user, shoot }) => {
    await page.goto(mentor)

    await openProjectMenu(page, user)
    await user.pressMenuItem('Rename project')
    await user.expectRole('dialog', 'Rename project')
    await shoot()
  })

  shot('Rename project in the command palette', async ({ page, user, shoot }) => {
    await page.goto(mentor)

    await openCommandPalette(user)
    await user.typeText('rename')
    await shoot()
  })

  statusShot('waiting for you', mentor, 'Waiting for you: Reviewing the analysis')
  // The chat says the same words, so the status bar is read by its link.
  statusShot('working', `${mentor}?mock-run-status=running`, {
    role: 'link',
    name: 'Working: Analysing the interviews',
  })
  statusShot('done', `${mentor}?mock-run-status=done`, {
    role: 'link',
    name: /^Done/,
  })
  statusShot('not started', `${mentor}?mock-runs=empty`, {
    role: 'link',
    name: /^Not started/,
  })
  statusShot('loading', `${mentor}?mock-threads=loading`, 'Loading status')
  statusShot('error', `${mentor}?mock-threads=error`, 'Failed to load the status.')
  // The amounts of the budget show in a tooltip, so the meter is what the page waits for.
  statusShot('budget near its limit', `${mentor}?mock-budget=warning`, {
    role: 'progressbar',
    name: 'Monthly budget used',
  })
  statusShot('budget nearly spent', `${mentor}?mock-budget=danger`, {
    role: 'progressbar',
    name: 'Monthly budget used',
  })

  shot('Status: failed, with the reason in a tooltip', async ({ page, user, shoot }) => {
    await page.goto(`${mentor}?mock-run-status=failed`)

    const link = page.getByRole('link', { name: /^Failed/ })
    await link.hover()
    await user.expectRole('tooltip')
    await shoot({ hover: link })
  })

  shot('Stop run dialog', async ({ page, user, shoot }) => {
    await page.goto(mentor)

    // The prompt of the activity carries a stop of its own; this one stops from the status bar.
    await user.pressButton('Stop', page.getByRole('contentinfo'))
    await user.expectRole('alertdialog', 'Stop the run?')
    await shoot()
  })
})
