import type { Page } from '@playwright/test'

import { projectIds } from '../../../src/mocks/shared/db/mock-ids.constants'
import { userViewUrl } from '../../shared/backend-env.constants'
import type { UserSteps } from '../../shared/steps'
import { screenshots } from '../screenshot.utils'

// The playground of a project in the user view.
const mentor = `${userViewUrl}/projects/${projectIds.mentor}`
const library = `${userViewUrl}/projects/${projectIds.library}`
// A run at work, whose agent says the latest note of it.
const working = `${mentor}?mock-run-status=running`
const note = /Two of them/

/** Waits until the agent stands on the stage and the stage says the words that name its state. */
async function expectStage(page: Page, words: string | RegExp) {
  const stage = page.locator('[data-slot="playground-stage"]')
  await stage.locator('[data-slot="playground-actor"]').first().waitFor()
  await stage.getByText(words).first().waitFor()
}

/** Opens the menu of an agent from its face on the rail. */
async function openAgentMenu(page: Page, user: UserSteps, agent: string) {
  await user.pressButton(agent, page.getByRole('navigation', { name: 'Agents' }))
  await user.expectRole('menu', agent)
}

screenshots('Playground', (shot) => {
  const stageShot = (name: string, address: string, words: string | RegExp) => {
    shot(name, async ({ page, shoot }) => {
      await page.goto(address)

      await expectStage(page, words)
      await shoot()
    })
  }

  stageShot('Waiting for a review', mentor, 'Waiting for you')
  stageShot('Working', working, note)
  stageShot('Interview with a persona', library, 'Phong')
  stageShot('Failed', `${mentor}?mock-run-status=failed`, 'Failed')
  stageShot('Finished', `${mentor}?mock-run-status=done`, 'Done')

  shot.at('Project with no run', `${library}?mock-threads=empty`)
  shot('Threads loading', async ({ page, user, shoot }) => {
    await page.goto(`${mentor}?mock-threads=loading`)

    await user.expectLabel('Loading the activity')
    await shoot()
  })
  shot('Runs loading', async ({ page, user, shoot }) => {
    await page.goto(`${mentor}?mock-runs=loading`)

    await user.expectLabel('Loading the activity')
    await shoot()
  })

  shot('Runs failing', async ({ page, shoot }) => {
    await page.goto(`${mentor}?mock-runs=error`)

    // The toast comes once the app has tried again.
    await page.locator('[data-sonner-toast]').waitFor()
    await shoot()
  })

  shot('Review answered', async ({ page, user, shoot }) => {
    await page.goto(mentor)

    await user.sendReview()
    await page.getByRole('radio', { name: 'Approve analysis' }).waitFor({ state: 'hidden' })
    await shoot()
  })

  shot('Stop run dialog', async ({ page, user, shoot }) => {
    await page.goto(working)

    await expectStage(page, note)
    await user.pressButton('Stop')
    await user.expectRole('alertdialog', 'Stop the run?')
    await shoot()
  })

  shot('Stopped', async ({ page, user, shoot }) => {
    await page.goto(working)

    await expectStage(page, note)
    await user.pressButton('Stop')
    await user.pressAlertDialogButton('Stop run')
    const status = page.getByRole('group', { name: 'Run status' })
    await status.getByText('Stopped', { exact: true }).waitFor()
    await shoot()
  })

  shot('Documents beside the stage', async ({ page, user, shoot }) => {
    await page.goto(`${library}?reader=documents`)

    await user.expectRole('heading', 'Documents')
    await expectStage(page, 'Phong')
    await shoot()
  })

  shot('Working with the documents beside', async ({ page, user, shoot }) => {
    await page.goto(`${working}&reader=documents`)

    await user.expectRole('heading', 'Documents')
    await expectStage(page, note)
    await shoot()
  })

  shot('Menu of an agent', async ({ page, user, shoot }) => {
    await page.goto(working)

    await expectStage(page, note)
    await openAgentMenu(page, user, 'Analyst')
    await shoot({ hover: page.getByRole('menu', { name: 'Analyst' }) })
  })

  shot('Models of an agent', async ({ page, user, shoot }) => {
    await page.goto(working)

    await expectStage(page, note)
    // By the keyboard: the values beside a menu close when the pointer leaves, which `shoot` moves away.
    await page.getByRole('button', { name: 'Analyst' }).focus()
    await user.pressKey('Enter')
    await user.expectRole('menu', 'Analyst')
    await user.pressKey('ArrowRight')
    await user.expectRole('menuitemradio', 'Server default')
    await shoot()
  })
})
