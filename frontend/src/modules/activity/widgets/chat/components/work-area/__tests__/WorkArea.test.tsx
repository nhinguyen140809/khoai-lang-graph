import { act, screen, waitFor } from '@testing-library/react'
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
    setQuery('work=chat')
    const { container } = renderUserChat()

    await expectText('I want to build an online platform for university students to find mentors.')
    // The stack floats above the island with the status of the run; the rail of the agents is of
    // the playground alone, so the chat holds none of it.
    await expectRole('group', 'Progress')
    expectNoRole('navigation', 'Agents')
    await expectRole('textbox', 'Message to the agents')

    const stack = container.querySelector('[data-slot="floating-stack"]')
    expect(stack).toHaveClass('left-2', 'top-2')
    await expectNoAccessibilityViolations()
  })

  it('sets the prompt alone on an island in the chat, under the review that waits', async () => {
    setQuery('work=chat')
    const { container } = renderUserChat()

    await waitFor(() => {
      expect(container.querySelector('[data-island]')).toHaveTextContent('Open playground')
    })
    expect(container.querySelector('[data-island]')).not.toHaveTextContent('Waiting for you')
  })

  it('keeps the agent of the stage out of sight under a review that waits in the chat', async () => {
    setQuery('work=chat')
    const { container } = renderUserChat()

    await waitFor(() => {
      expect(container.querySelector('[data-slot="playground-stage"]')).toHaveAttribute(
        'data-hidden',
      )
    })
  })

  it('opens the chat from the button, into the query of the page', async () => {
    setPathname('/projects/p1')
    renderUserChat()

    await pressButton('Open chat')

    // The chat goes into the address, as a step of the history, so that Back leaves it.
    expect(routerMock.push).toHaveBeenCalledWith('/projects/p1?work=chat', { scroll: false })
  })

  it('comes back to the playground from the chat, replacing the address', async () => {
    setPathname('/projects/p1')
    setQuery('work=chat')
    renderUserChat()

    await pressButton('Open playground')

    expect(routerMock.replace).toHaveBeenCalledWith('/projects/p1', { scroll: false })
  })

  it('in the playground: the island tucks away, the stack holds itself open and names the stage', async () => {
    const { container } = renderUserChat()

    // The island plays its way back into the button before it leaves; with it goes the chat it
    // held, and what stays is the playground on the background of the app.
    await waitFor(() => {
      expectNoText('I want to build an online platform for university students to find mentors.')
    })
    expect(container.querySelector('[data-island]')).toBeNull()
    await expectRole('button', 'Open chat')
    // The run waits at the review of the analysis: the stage bold and in the color of the
    // status, the status itself quiet under it, in the card of the status.
    const status = await screen.findByRole('group', { name: 'Progress' })
    await waitFor(() => {
      expect(status).toHaveTextContent('Reviewing the analysis')
      expect(status).toHaveTextContent('Waiting for you')
    })
    // One place over the prompt, one thing in it: the review that waits holds it, and the news
    // of the run that would say itself under it stays quiet, for the run says nothing new while
    // it waits.
    await expectText(/Review the requirements analysis/)
    // What the place said before the review slides out of it; it has gone once it has.
    await waitFor(() => {
      expectNoText('one conflict')
      expectNoText('the mentees want to book in a few minutes')
    })
    await expectNoAccessibilityViolations()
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

  it('with the reader beside in the playground, the stack keeps its place, its card closed and its rail gone', async () => {
    setQuery('reader=documents')
    const { container } = renderUserChat()

    // The reader beside takes its share of the room: the stack keeps its place at the corner.
    await expectRole('button', 'Open chat')
    const stack = container.querySelector('[data-slot="floating-stack"]')
    expect(stack).toHaveClass('left-0', 'top-0')
    // The status card keeps the stage it is at, closed as it is: it carries no expanded form.
    await waitFor(() => {
      expect(screen.getByRole('group', { name: 'Progress' })).toHaveTextContent(
        'Reviewing the analysis',
      )
    })
    expect(
      container.querySelector('[data-slot="floating-surface"][data-expanded="true"]'),
    ).toBeNull()
    // The rail of the agents leaves entirely, for the shared room leaves no place for it.
    expectNoRole('navigation', 'Agents')
    await expectNoAccessibilityViolations()
  })

  it('with the reader beside in the chat, the stack draws in and its rail leaves', async () => {
    setQuery('work=chat&reader=documents')
    const { container } = renderUserChat()

    await expectText(/Review the requirements analysis/)

    const stack = container.querySelector('[data-slot="floating-stack"]')
    expect(stack).toHaveClass('left-2', 'top-2')
    expectNoRole('navigation', 'Agents')
  })

  it('opens the menu of an agent on a rest over its face, and saves the model chosen for it', async () => {
    const saved = spyOnToast('success')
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

    // The menu stays after the choice: the other field may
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

  it('opens the status card to a focus as to a pointer', async () => {
    setQuery('work=chat')
    const { container } = renderUserChat()
    const card = await screen.findByRole('group', { name: 'Run status' })
    expect(card).not.toHaveAttribute('data-expanded')

    act(() => {
      card.focus()
    })

    expect(container.querySelector('[data-slot="floating-surface"]')).toHaveAttribute(
      'data-expanded',
      'true',
    )
  })

  it('opens the menu with the model the settings of the user name for the agent', async () => {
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
