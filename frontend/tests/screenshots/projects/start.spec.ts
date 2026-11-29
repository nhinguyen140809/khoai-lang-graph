import { userViewUrl } from '../../shared/backend-env.constants'
import type { UserSteps } from '../../shared/steps'
import { screenshots } from '../screenshot.utils'

// The specs of the user view name its host; the other specs run at the host of the developer view.
const start = `${userViewUrl}/`
const prompt = 'What do you want to build?'

async function openCommandPalette(user: UserSteps) {
  await user.pressButton('Search')
  await user.expectRole('dialog', 'Command palette')
}

screenshots('Start page', (shot) => {
  shot.at('Projects', start)
  shot.at('Projects loading', `${start}?mock-projects=loading`)
  shot('Projects failing', async ({ page, user, shoot }) => {
    await page.goto(`${start}?mock-projects=error`)

    await user.expectRole('heading', 'Something went wrong')
    await shoot({ fullPage: true })
  })
  shot.at('No project yet', `${start}?mock-projects=empty`)
  shot.at('Projects with a run at work', `${start}?mock-run-status=running`, { fullPage: true })

  shot('Prompt with an idea', async ({ page, user, shoot }) => {
    await page.goto(start)

    await user.fillTextbox(prompt, 'Thesis tracker\nFor the supervisors of a faculty.')
    await shoot()
  })

  shot('Create project dialog', async ({ page, user, shoot }) => {
    await page.goto(start)

    await user.fillTextbox(prompt, 'Thesis tracker')
    await user.pressButton('Create project', page.getByRole('main'))
    await user.expectRole('dialog', 'Create project')
    await shoot()
  })

  shot('Command palette', async ({ page, user, shoot }) => {
    await page.goto(start)

    await openCommandPalette(user)
    await shoot()
  })
})
