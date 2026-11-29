import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { LatestStepNote } from '@/modules/activity/entities'
import { swapMs } from '@/shared/components/animation'
import { readingMsOf } from '@/shared/lib/transient'
import { renderWithProviders } from '@/test/render'
import { advanceTimers, withFakeTimers } from '@/test/steps'

import { StageBubble } from '../components/StageBubble'
import type { StageView } from '../work-area.types'

const text = 'Comparing the three interviews.'
const note: LatestStepNote = {
  note: { kind: 'doing', tool: null, text, created_at: '2026-10-06T08:40:00Z' },
  isInProgress: true,
}

const view = (said: Partial<StageView>): StageView => ({
  mood: 'working',
  acts: [],
  note: null,
  line: undefined,
  caption: undefined,
  subjectItemId: undefined,
  ...said,
})

const bubble = (actorId: string, said: Partial<StageView>, isCovered = false) => (
  <StageBubble actorId={actorId} view={view(said)} side="right" isCovered={isCovered} />
)

/** Whether the bubble holds a text once what left it before has gone. */
const isHolding = (said: string) => {
  advanceTimers(swapMs + 1)
  return screen.queryByText(said) !== null
}

describe('StageBubble', () => {
  withFakeTimers()

  it('says a note for as long as it reads', () => {
    renderWithProviders(bubble('reading', { note }))
    expect(isHolding(text)).toBe(true)

    advanceTimers(readingMsOf(text))

    expect(isHolding(text)).toBe(false)
  })

  it('keeps the status that holds the work up', () => {
    renderWithProviders(bubble('waiting', { line: 'Waiting for you' }))

    advanceTimers(readingMsOf('Waiting for you') * 2)

    expect(isHolding('Waiting for you')).toBe(true)
  })

  it('never says a note that arrived while the stage was covered', () => {
    const { rerender } = renderWithProviders(bubble('covered', { note }, true))
    expect(isHolding(text)).toBe(false)

    rerender(bubble('covered', { note }))

    expect(isHolding(text)).toBe(false)
  })
})
