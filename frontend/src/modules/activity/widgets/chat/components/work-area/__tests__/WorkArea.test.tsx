import { screen, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { UserActivityChat } from '@/modules/activity/widgets/chat'
import { projectIds } from '@/mocks/shared/db'
import { ViewProvider } from '@/shared/lib/view'
import { renderWithProviders } from '@/test/render'
import {
  expectNoAccessibilityViolations,
  expectNoText,
  expectText,
  hoverAway,
  hoverOver,
  pressButton,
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
    expect(screen.getByRole('navigation', { name: 'Agents' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Progress' })).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Message to the agents' })).toBeInTheDocument()

    const stack = container.querySelector('[data-slot="floating-stack"]')
    expect(stack).toHaveClass('left-2', 'top-2')
    await expectNoAccessibilityViolations()
  })

  it('opens the playground: the island tucks away, the stack holds itself open and names the stage', async () => {
    renderUserChat()

    await pressButton('Open playground')

    // The island is gone, and with it the chat it held.
    await expectNoText('I want to build an online platform for university students to find mentors.')
    expect(screen.getByRole('button', { name: 'Open chat' })).toBeInTheDocument()
    // The run waits at the review of the analysis, and says so under its bar of stages.
    await expectText('Reviewing the analysis, Waiting for you')
    // Every agent of the two workflows is in the rail, the one that answers a message about the
    // app after a line of its own.
    expect(screen.getAllByRole('button', { name: 'Planner' }).length).toBeGreaterThan(0)
    expect(screen.getAllByRole('button', { name: 'Interviewer' }).length).toBeGreaterThan(0)
    expect(screen.getAllByRole('button', { name: 'Assistant' }).length).toBeGreaterThan(0)
    // The agent of the stage the run is at is the one pressed in the rail; a review stage has no
    // agent of its own, so the analyst whose work is under review stands in.
    expect(screen.getAllByRole('button', { name: 'Analyst', pressed: true }).length).toBeGreaterThan(0)
  })

  it('comes back to the chat from the playground', async () => {
    renderUserChat()

    await pressButton('Open playground')
    await expectText('Reviewing the analysis, Waiting for you')
    await pressButton('Open chat')

    await expectText('I want to build an online platform for university students to find mentors.')
  })

  it('opens the card of an agent on a rest over its face, and keeps what the user chose for it', async () => {
    renderUserChat()
    await pressButton('Open playground')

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

    await pressButton('Claude Haiku 5')
    await pressButton('Medium')
    await pressButton('Apply')
    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: 'Planner' })).not.toBeInTheDocument()
    })

    // What was chosen comes back when the card opens again.
    await hoverOver(planner)
    const again = await screen.findByRole('dialog', { name: 'Planner' })
    expect(withinCard(again, 'Claude Haiku 5')).toHaveAttribute('aria-pressed', 'true')
    expect(withinCard(again, 'Medium')).toHaveAttribute('aria-pressed', 'true')

    // The card closes a moment after the pointer has left it.
    await hoverAway(planner)
    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: 'Planner' })).not.toBeInTheDocument()
    })
  })
})

/** The chip of the card with this text, among the chips of its fields. */
function withinCard(card: HTMLElement, text: string) {
  const chip = [...card.querySelectorAll('button')].find((button) =>
    button.textContent?.includes(text),
  )
  expect(chip, `the chip ${text} of the card`).toBeDefined()
  return chip as HTMLElement
}
