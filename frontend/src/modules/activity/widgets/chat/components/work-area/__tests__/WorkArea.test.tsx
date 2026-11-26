import { screen, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { projectIds } from '@/mocks/shared/db'
import { UserActivityChat } from '@/modules/activity/widgets/chat'
import { ViewProvider } from '@/shared/lib/view'
import { routerMock, setPathname, setQuery } from '@/test/next-stubs'
import { renderWithProviders } from '@/test/render'
import {
  expectNoAccessibilityViolations,
  expectNoRole,
  expectNoText,
  expectRole,
  expectText,
  hoverAway,
  hoverOver,
  pressButton,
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

  it('opens the card of an agent on a rest over its face, and saves the model chosen for it', async () => {
    const saved = spyOnToast('success')
    setQuery('work=playground')
    renderUserChat()

    const planner = await screen.findByRole('button', { name: 'Planner' })
    await hoverOver(planner)

    // The card names the agent, the stage it works in, and the models of the catalog that serve
    // its role, with the default of the server among them.
    const card = await screen.findByRole('dialog', { name: 'Planner' })
    await waitFor(() => {
      expect(card).toHaveTextContent('Works in Planning the interviews')
    })
    expect(card).toHaveTextContent('Server default')
    expect(card).toHaveTextContent('Claude Haiku 5')

    // The model saves with Apply, and what was saved comes back when the card opens again.
    await pressButton('Claude Haiku 5')
    await pressButton('Medium')
    await pressButton('Apply')
    await waitFor(() => {
      expectNoRole('dialog', 'Planner')
    })
    await waitFor(() => {
      expect(saved).toHaveBeenCalledWith('Model saved.')
    })

    await hoverOver(planner)
    const again = await screen.findByRole('dialog', { name: 'Planner' })
    expect(chipOf(again, 'Claude Haiku 5')).toHaveAttribute('aria-pressed', 'true')
    expect(chipOf(again, 'Medium')).toHaveAttribute('aria-pressed', 'true')

    // The card closes a moment after the pointer has left it.
    await hoverAway(planner)
    await waitFor(() => {
      expectNoRole('dialog', 'Planner')
    })
  })

  it('opens the card with the model the settings of the user name for the agent', async () => {
    setQuery('work=playground')
    renderUserChat()

    // The mock settings name the model of the analyst.
    const analyst = await screen.findByRole('button', { name: 'Analyst' })
    await hoverOver(analyst)

    const card = await screen.findByRole('dialog', { name: 'Analyst' })
    expect(chipOf(card, 'Claude Opus 5')).toHaveAttribute('aria-pressed', 'true')
  })
})

/** The chip of the card with this text, among the chips of its fields. */
function chipOf(card: HTMLElement, text: string) {
  const chip = [...card.querySelectorAll('button')].find((button) =>
    button.textContent.includes(text),
  )
  expect(chip, `the chip ${text} of the card`).toBeDefined()
  return chip as HTMLElement
}
