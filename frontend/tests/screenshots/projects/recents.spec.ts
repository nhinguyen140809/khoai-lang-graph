import { userViewUrl } from '../../shared/backend-env.constants'
import { screenshots, scrollTo } from '../screenshot.utils'

const recents = `${userViewUrl}/recents`

screenshots('Recents', (shot) => {
  shot.at('Projects', recents)
  shot.at('Loading', `${recents}?mock-projects=loading`)
  shot('Failing', async ({ page, user, shoot }) => {
    await page.goto(`${recents}?mock-projects=error`)

    await user.expectRole('heading', 'Something went wrong')
    await shoot()
  })
  shot.at('No project yet', `${recents}?mock-projects=empty`)

  shot('Search with words', async ({ page, user, shoot }) => {
    await page.goto(recents)

    await user.pressButton('Search projects', page.getByRole('main'))
    await user.fillTextbox('Search projects', 'club', page.getByRole('main'))
    await user.expectRole('link', 'Student club manager')
    await shoot()
  })

  shot('Filters', async ({ page, user, shoot }) => {
    await page.goto(recents)

    await user.openFilters()
    await shoot()
  })

  shot('The projects that wait for the user', async ({ page, user, shoot }) => {
    await page.goto(recents)

    await user.applyFilter('Waiting for you')
    await user.expectRole('button', /^Filter\W+1 applied$/)
    await shoot()
  })

  shot('No project matches the filters', async ({ page, user, shoot }) => {
    await page.goto(recents)

    await user.applyFilter('In the last day')
    await user.expectRole('heading', 'No projects match the filters')
    await shoot()
  })

  shot('Archived projects', async ({ page, shoot }) => {
    await page.goto(recents)

    await page.getByRole('tab', { name: 'Archived' }).click()
    await shoot()
  })

  shot('Menu of a project', async ({ page, user, shoot }) => {
    await page.goto(recents)

    await user.pressButton('Actions for Mentor platform')
    await user.expectRole('menu')
    await shoot()
  })

  shot('The end of a long list', async ({ page, shoot }) => {
    await page.goto(`${recents}?mock-projects=many`)

    await scrollTo(page.getByRole('button', { name: 'Show more projects' }))
    await shoot()
  })
})
