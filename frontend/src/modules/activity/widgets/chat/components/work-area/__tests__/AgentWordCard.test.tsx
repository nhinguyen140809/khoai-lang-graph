import { describe, expect, it } from 'vitest'

import { buildMessage } from '@/mocks/messages/messages.fixtures'
import { buildRun } from '@/mocks/runs/fixtures/runs.fixtures'
import { projectIds, runIds, threadIds } from '@/mocks/shared/db'
import { renderWithProviders } from '@/test/render'
import { expectNoAccessibilityViolations, expectRole, expectText } from '@/test/steps'

import { AgentWordCard } from '../components/AgentWordCard'

/** The run that the analyst speaks in, as the fixtures hold it. */
const run = buildRun({
  id: runIds.mentorMain3,
  thread_id: threadIds.mentorMain,
  project_id: projectIds.mentor,
  number: 3,
})

/** A word of the analyst of that run. */
const word = (content: string) =>
  buildMessage({
    id: 'm1',
    thread_id: threadIds.mentorMain,
    sequence: 5,
    run_id: runIds.mentorMain3,
    author: 'agent',
    agent_role: 'analyst',
    content,
    artifact_refs: [],
    item_refs: [],
    created_at: '2026-10-06T08:41:00Z',
  })

describe('AgentWordCard', () => {
  it('takes its room in the place that shows it, which would clip an island out of the flow', () => {
    const { container } = renderWithProviders(<AgentWordCard run={run} message={word('Done.')} />)

    expect(container.querySelector('[data-slot="floating-surface"]')).not.toHaveClass('absolute')
  })

  it('shows the word as the entry of the chat: the name and the face of its agent, and its words', async () => {
    renderWithProviders(
      <AgentWordCard
        run={run}
        message={word('I found **one conflict** between the interviews.')}
      />,
    )

    await expectRole('status')
    await expectText('one conflict')
    // The agent of the word names it, with the face it is drawn by.
    await expectText('Analyst')
    await expectNoAccessibilityViolations()
  })
})
