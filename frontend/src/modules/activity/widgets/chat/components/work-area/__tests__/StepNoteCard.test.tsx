import { describe, expect, it } from 'vitest'

import type { LatestStepNote } from '@/modules/activity/entities'
import { renderWithProviders } from '@/test/render'
import { expectNoAccessibilityViolations, expectRole, expectText } from '@/test/steps'

import { StepNoteCard } from '../components/StepNoteCard'

/** A note of the work of a run, said at a time of its own. */
const note = (text: string): LatestStepNote => ({
  note: { kind: 'doing', tool: null, text, created_at: '2026-10-06T08:40:00Z' },
  isInProgress: false,
})

describe('StepNoteCard', () => {
  it('takes its room in the place that shows it, which would clip an island out of the flow', () => {
    const { container } = renderWithProviders(<StepNoteCard note={note('Reading.')} />)

    expect(container.querySelector('[data-slot="floating-surface"]')).not.toHaveClass('absolute')
  })

  it('shows the note as the line of the chat', async () => {
    renderWithProviders(<StepNoteCard note={note('Comparing the three interviews.')} />)

    await expectRole('status')
    await expectText('Comparing the three interviews.')
    await expectNoAccessibilityViolations()
  })
})
