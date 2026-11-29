import { waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { projectIds } from '@/mocks/shared/db'
import { UserActivityChat } from '@/modules/activity/widgets/chat'
import { PlaygroundBackground } from '@/shared/components/background'
import { assertPresent } from '@/shared/lib/guards'
import { ViewProvider } from '@/shared/lib/view'
import { openPage } from '@/test/msw'
import { setQuery } from '@/test/next-stubs'
import { renderWithProviders } from '@/test/render'
import { spyOnToast } from '@/test/steps'

/** The chat of a project in the user view, with the stage of the playground behind it. */
function renderChat(projectId: string) {
  return renderWithProviders(
    <ViewProvider value="user">
      <PlaygroundBackground />
      <UserActivityChat projectId={projectId} />
    </ViewProvider>,
  )
}

const stageOf = (container: HTMLElement) =>
  assertPresent(
    container.querySelector<HTMLElement>('[data-slot="playground-stage"]'),
    'There is no stage',
  )

const actorsOf = (container: HTMLElement) =>
  Array.from(stageOf(container).querySelectorAll('[data-slot="playground-actor"]'))

describe('PlaygroundStage', () => {
  it('shows the agent of the interview with the persona it talks with, under the title of the stage', async () => {
    const { container } = renderChat(projectIds.library)

    // The acts around the agent may add marks of their own before its name.
    await waitFor(() => {
      expect(actorsOf(container).map((actor) => actor.textContent)).toEqual([
        expect.stringMatching(/Interviewer$/),
        'Phong',
      ])
    })
    expect(stageOf(container)).toHaveTextContent('Interviewing')
    // The persona looks back at the agent.
    expect(stageOf(container).querySelector('[data-slot="human-face"]')).toHaveClass('-scale-x-100')
  })

  it('shows one agent, waiting, while a review waits for the user', async () => {
    const { container } = renderChat(projectIds.mentor)

    await waitFor(() => {
      expect(actorsOf(container).map((actor) => actor.textContent)).toEqual([
        'Waiting for youAnalyst',
      ])
    })
    expect(stageOf(container).querySelector('[data-slot="face"]')).toHaveAttribute(
      'data-mood',
      'waiting',
    )
    // The sky and the ground take the color of the wait.
    expect(container.querySelector('[data-slot="playground-background"]')).toHaveAttribute(
      'data-tone',
      'warning',
    )
  })

  it('has the agent say the latest note of its work, with its acts around it', async () => {
    openPage('/?mock-run-status=running')
    const { container } = renderChat(projectIds.mentor)

    await waitFor(() => {
      expect(actorsOf(container)[0]).toHaveTextContent(/Two of them disagree.*Analyst/)
    })
    expect(stageOf(container).querySelector('[data-slot="actor"]')).not.toBeNull()
    // With no one beside it, it speaks to the right.
    expect(stageOf(container).querySelector('[data-slot="playground-bubble"]')).toHaveAttribute(
      'data-side',
      'right',
    )
  })

  it.each([
    { mode: 'chat', query: 'work=chat', lines: true },
    { mode: 'playground', query: '', lines: false },
  ])('loads the $mode mode with its lines, or with a glint on the stage', ({ query, lines }) => {
    openPage('/?mock-threads=loading')
    setQuery(query)
    const { container } = renderChat(projectIds.mentor)

    // The lines load in the island of the chat, with the playground behind it.
    expect(container.querySelector('[data-slot="zoom"] [data-slot="skeleton"]') !== null).toBe(
      lines,
    )
    expect(container.querySelector('[data-slot="glint"]') !== null).toBe(!lines)
  })

  it('shows a glint and no agent while it is not known who is at work', async () => {
    openPage('/?mock-runs=loading')
    const { container } = renderChat(projectIds.mentor)

    await waitFor(() => {
      expect(stageOf(container).querySelector('[data-slot="glint"]')).not.toBeNull()
    })
    expect(stageOf(container)).toHaveTextContent('')
  })

  it('says a load that failed in a toast to try it again, with no one on the stage', async () => {
    const toastError = spyOnToast('error')
    openPage('/?mock-runs=error')
    const { container } = renderChat(projectIds.mentor)

    await waitFor(() => {
      expect(toastError).toHaveBeenCalled()
    })
    const [message, options] = toastError.mock.calls[0] ?? []
    expect(message).toBe('The activity could not be loaded.')
    expect(options).toMatchObject({ action: { label: 'Try again' } })
    expect(actorsOf(container)).toHaveLength(0)
  })

  it('says nothing and names no one while the chat covers it', async () => {
    setQuery('work=chat')
    const { container } = renderChat(projectIds.library)

    await waitFor(() => {
      expect(actorsOf(container).length).toBeGreaterThan(0)
    })

    expect(stageOf(container)).toHaveTextContent('')
  })
})
