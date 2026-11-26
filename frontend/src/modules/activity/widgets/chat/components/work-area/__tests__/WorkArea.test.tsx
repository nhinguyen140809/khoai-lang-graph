import { screen, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { server } from '@/mocks/msw-server.setup'
import { projectIds } from '@/mocks/shared/db'
import { UserActivityChat } from '@/modules/activity/widgets/chat'
import { apiEndpoints } from '@/shared/api/endpoints'
import { HttpMethod } from '@/shared/api/http'
import { ViewProvider } from '@/shared/lib/view'
import { serverErrorOn } from '@/test/msw'
import { routerMock, setPathname, setQuery } from '@/test/next-stubs'
import { renderWithProviders } from '@/test/render'
import {
  expectAttribute,
  expectNoAccessibilityViolations,
  expectNoRole,
  expectNoText,
  expectRole,
  expectText,
  hoverOver,
  press,
  pressButton,
  pressKeys,
  spyOnToast,
} from '@/test/steps'

/** The chat of a project, as the user view draws it: inside the work area. */
function renderUserChat() {
  return renderWithProviders(
    <ViewProvider value="user">
      <UserActivityChat projectId={projectIds.mentor} />
    </ViewProvider>,
  )
}

describe('WorkArea', () => {
  it('holds the chat in an island, with the stack at its top left and the prompt floating under it', async () => {
    const { container } = renderUserChat()

    await expectText('I want to build an online platform for university students to find mentors.')
    // The stack floats above the island: the rail of the agents, and the status of the run.
    await expectRole('navigation', 'Agents')
    await expectRole('group', 'Progress')
    await expectRole('textbox', 'Message to the agents')

    const stack = container.querySelector('[data-slot="floating-stack"]')
    expect(stack).toHaveClass('left-2', 'top-2')
    await expectNoAccessibilityViolations()
  })

  it('opens the playground from the button, into the query of the page', async () => {
    setPathname('/projects/p1')
    renderUserChat()

    await pressButton('Open playground')

    // The playground goes into the address, as a step of the history, so that Back leaves it.
    expect(routerMock.push).toHaveBeenCalledWith('/projects/p1?work=playground', {
      scroll: false,
    })
  })

  it('comes back to the chat from the playground, replacing the address', async () => {
    setPathname('/projects/p1')
    setQuery('work=playground')
    renderUserChat()

    await pressButton('Open chat')

    expect(routerMock.replace).toHaveBeenCalledWith('/projects/p1', { scroll: false })
  })

  it('in the playground: the island tucks away, the stack holds itself open and names the stage', async () => {
    setQuery('work=playground')
    renderUserChat()

    // The island plays its way back into the button before it leaves; with it goes the chat it
    // held, and what stays is the playground on the background of the app.
    await waitFor(() => {
      expectNoText('I want to build an online platform for university students to find mentors.')
    })
    await expectRole('button', 'Open chat')
    // The run waits at the review of the analysis, and says so under its bar of stages.
    await expectText('Reviewing the analysis, Waiting for you')
    // Every agent of the two workflows is in the rail, the one that answers a message about the
    // app after a line of its own.
    expect((await screen.findAllByRole('button', { name: 'Planner' })).length).toBeGreaterThan(0)
    expect((await screen.findAllByRole('button', { name: 'Interviewer' })).length).toBeGreaterThan(
      0,
    )
    expect((await screen.findAllByRole('button', { name: 'Assistant' })).length).toBeGreaterThan(0)
    // The agent of the stage the run is at is the one pressed in the rail; a review stage has no
    // agent of its own, so the analyst whose work is under review stands in.
    expect(
      (await screen.findAllByRole('button', { name: 'Analyst', pressed: true })).length,
    ).toBeGreaterThan(0)
  })

  it('opens the menu of an agent on a rest over its face, and saves the model chosen for it', async () => {
    const saved = spyOnToast('success')
    setQuery('work=playground')
    renderUserChat()

    const planner = await screen.findByRole('button', { name: 'Planner' })
    await hoverOver(planner)

    // The menu names the agent with the stage it works in, and an entry for each thing the user
    // chooses, which shows the choice of now beside it.
    const menu = await screen.findByRole('menu', { name: 'Planner' })
    await waitFor(() => {
      expect(menu).toHaveTextContent('Planning the interviews')
    })
    expect(menu).toHaveTextContent('Effort')

    // The model opens its values beside it, and a choice applies at once.
    await press(await screen.findByRole('menuitem', { name: /Model/ }))
    await expectRole('menuitemradio', 'Claude Haiku 5')
    await press(await screen.findByRole('menuitemradio', { name: 'Claude Haiku 5' }))
    await waitFor(() => {
      expect(saved).toHaveBeenCalledWith('Model saved.')
    })

    // The menu stays after the choice, as the filters of the side list do: the other field may
    // be set in the same visit, and the choice shows beside its entry.
    await waitFor(() => {
      expect(menu).toHaveTextContent('Claude Haiku 5')
    })

    // The menu goes with the Escape key, as menus do: while it is open, the rail under it takes
    // no pointer, so the closing of the pointer is the keyboard's to say.
    await pressKeys('{Escape}')
    await waitFor(() => {
      expectNoRole('menu', 'Planner')
    })
  })

  it('says in the menu that the models could not load, with a way to try again', async () => {
    server.use(serverErrorOn(HttpMethod.Get, apiEndpoints.modelSettings.path()))
    setQuery('work=playground')
    renderUserChat()

    await hoverOver(await screen.findByRole('button', { name: 'Analyst' }))
    const menu = await screen.findByRole('menu', { name: 'Analyst' })
    await waitFor(() => {
      expect(menu).toHaveTextContent('Unavailable')
    })
    await press(await screen.findByRole('menuitem', { name: /Model/ }))

    await expectText('The models could not be loaded.')
    await expectRole('menuitem', 'Try again')
  })

  it('opens the menu with the model the settings of the user name for the agent', async () => {
    setQuery('work=playground')
    renderUserChat()

    // The mock settings name the model of the analyst.
    const analyst = await screen.findByRole('button', { name: 'Analyst' })
    await hoverOver(analyst)
    await screen.findByRole('menu', { name: 'Analyst' })

    await press(await screen.findByRole('menuitem', { name: /Model/ }))
    await waitFor(() => {
      expectAttribute('menuitemradio', 'Claude Opus 5', 'aria-checked', 'true')
    })
  })
})
