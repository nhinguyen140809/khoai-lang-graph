import { projectIds } from '../../../src/mocks/shared/db/mock-ids.constants'
import { userViewUrl } from '../../shared/backend-env.constants'
import type { UserSteps } from '../../shared/steps'
import { screenshots } from '../screenshot.utils'

// The chat of a project in the user view.
const project = `${userViewUrl}/projects/${projectIds.mentor}?work=chat`
const libraryProject = `${userViewUrl}/projects/${projectIds.library}?work=chat`

screenshots('Chat', (shot) => {
  shot.at('Waiting for a review', project)
  shot.at('Working', `${project}&mock-run-status=running`)
  shot.at('Failed', `${project}&mock-run-status=failed`)
  shot.at('Finished', `${project}&mock-run-status=done`)
  shot.at('Interviews in progress', libraryProject)
  shot.at('Project with no run', `${libraryProject}&mock-threads=empty`)
  /** Takes a state that fails once its error shows, which is after the app has tried again. */
  const failingShot = (name: string, address: string) => {
    shot(name, async ({ page, user, shoot }) => {
      await page.goto(address)

      await user.expectRole('heading', 'Something went wrong')
      await shoot()
    })
  }

  shot.at('Threads loading', `${project}&mock-threads=loading`)
  failingShot('Threads failing', `${project}&mock-threads=error`)
  shot.at('Messages loading', `${project}&mock-messages=loading`)
  shot('Messages failing', async ({ page, shoot }) => {
    await page.goto(`${project}&mock-messages=error`)

    // The review covers the error of the chat; the toast says it over everything.
    await page.locator('[data-sonner-toast]').waitFor()
    await shoot()
  })

  /** Takes a view of the reader beside the chat, reached by the links of the reader from its list of documents. */
  const readerShot = (name: string, links: (string | RegExp)[], heading: string | RegExp) => {
    shot(name, async ({ page, user, shoot }) => {
      await page.goto(`${project}&reader=documents`)

      await openInReader(user, page.getByRole('complementary'), links)
      await user.expectRole('heading', heading)
      await shoot()
    })
  }

  readerShot('Documents beside the chat', [], 'Documents')
  readerShot('A document beside the chat', ['Requirements analysis'], 'Requirements analysis')
  readerShot('A persona beside the chat', ['Interviewees', /^Interviewee$/, /Minh/], /Minh/)

  shot('Command palette in a project', async ({ page, user, shoot }) => {
    await page.goto(project)

    await user.pressButton('Search')
    await user.expectRole('dialog', 'Command palette')
    await shoot()
  })

  shot.at('Project not found', `${userViewUrl}/projects/missing`)
})

/** Follows links of the reader one after another, each the first one of its name. */
async function openInReader(
  user: UserSteps,
  reader: Parameters<UserSteps['pressLink']>[1],
  links: (string | RegExp)[],
) {
  for (const link of links) {
    await user.pressLink(link, reader)
  }
}
