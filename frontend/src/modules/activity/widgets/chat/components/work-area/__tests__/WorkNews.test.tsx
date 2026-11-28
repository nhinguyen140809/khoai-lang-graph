import { fireEvent, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { describe, expect, it } from 'vitest'

import { buildMessage } from '@/mocks/messages/messages.fixtures'
import type { LatestStepNote } from '@/modules/activity/entities'
import { swapMs } from '@/shared/components/animation'
import { createCalloutStore, useCallout, useCalloutPublisher } from '@/shared/lib/callout'
import { readingMsOf } from '@/shared/lib/transient'
import { renderWithProviders } from '@/test/render'
import { advanceTimers, withFakeTimers } from '@/test/steps'

import { NewsSlot } from '../components/WorkNews'
import { newestNewsOf, newsKeyOf, newsTextOf } from '../work-area.utils'

/** A word of an agent, said at a time of its own. */
const word = (id: string, created_at: string, content: string) =>
  buildMessage({
    id,
    thread_id: 't1',
    sequence: 2,
    run_id: 'r1',
    author: 'agent',
    agent_role: 'analyst',
    content,
    artifact_refs: [],
    item_refs: [],
    created_at,
  })

/** A note of the work, said at a time of its own. */
const note = (created_at: string, text: string): LatestStepNote => ({
  note: { kind: 'doing', tool: null, text, created_at },
  isInProgress: false,
})

/** The review that waits, as a node. */
const review = <p>The review that waits.</p>

/** What the place says, held as the content of a callout takes to be. */
function HeldText({ text }: { text: string }) {
  const callout = useCallout()
  return <div {...callout?.hold}>{text}</div>
}

/** The callout of a piece of news, as the work area says it. */
function calloutOf(news: Exclude<ReturnType<typeof newestNewsOf>, null>) {
  return {
    id: newsKeyOf(news),
    readMs: readingMsOf(newsTextOf(news)),
    content: <HeldText text={newsTextOf(news)} />,
  }
}

interface TestNewsProps {
  store: ReturnType<typeof createCalloutStore>
  word: ReturnType<typeof word> | null
  note: LatestStepNote | null
  review: ReactNode
  isLive: boolean
}

/**
 * The place with its news said into it, as the work area does: the newest of the word and the
 * note, said into a callout store whose place shows it.
 */
function TestNews({ store, word, note, review, isLive }: TestNewsProps) {
  const news = newestNewsOf(word, note)
  useCalloutPublisher(store, news === null ? null : calloutOf(news))
  return <NewsSlot store={store} review={review} isLive={isLive} />
}

/** The place with the news of the run, live in the playground. */
function renderSlot(
  props: Partial<Omit<TestNewsProps, 'store'>> = {},
  store = createCalloutStore(),
) {
  // The news the place begins with is said before it shows, as the news of a loaded page is.
  const begins = newestNewsOf(props.word ?? null, props.note ?? null)
  if (begins !== null) store.getState().show(calloutOf(begins))
  const view = renderWithProviders(
    <TestNews store={store} word={null} note={null} review={null} isLive {...props} />,
  )
  return {
    store,
    view,
    rerender: (next: Partial<Omit<TestNewsProps, 'store'>> = {}) => {
      view.rerender(
        <TestNews store={store} word={null} note={null} review={null} isLive {...next} />,
      )
    },
  }
}

/** Whether the place says this text now, with what left before it gone. */
const says = (text: string) => {
  advanceTimers(swapMs + 1)
  expect(screen.queryByText(text)).not.toBeNull()
}

/** Whether the place has gone quiet, with nothing of what it said left. */
const gone = (texts: string[]) => {
  advanceTimers(swapMs + 1)
  for (const text of texts) {
    expect(screen.queryByText(text)).toBeNull()
  }
}

describe('NewsSlot', () => {
  withFakeTimers()

  it('stays quiet with the news it begins with, which the chat has read already', () => {
    renderSlot({ word: word('m1', '2026-10-06T08:41:00Z', 'I read the interviews.') })

    gone(['I read the interviews.'])
  })

  it('shows the newest of what arrives, and it alone: the word past the note it follows', () => {
    const slot = renderSlot({ note: note('2026-10-06T08:40:00Z', 'Reading the interviews.') })

    slot.rerender({
      word: word('m2', '2026-10-06T08:41:00Z', 'I found one conflict.'),
      note: note('2026-10-06T08:40:00Z', 'Reading the interviews.'),
    })

    says('I found one conflict.')
    gone(['Reading the interviews.'])
  })

  it('replaces what it showed with what arrives newer, the note past the word', () => {
    const slot = renderSlot({ word: word('m1', '2026-10-06T08:40:00Z', 'I found one conflict.') })

    slot.rerender({
      word: word('m1', '2026-10-06T08:40:00Z', 'I found one conflict.'),
      note: note('2026-10-06T08:41:00Z', 'Comparing the three interviews.'),
    })

    says('Comparing the three interviews.')
    gone(['I found one conflict.'])
  })

  it('lets the review that waits hold the place, and never says what was said under it', () => {
    const slot = renderSlot({ word: word('m1', '2026-10-06T08:40:00Z', 'I found one conflict.') })

    slot.rerender({
      word: word('m2', '2026-10-06T08:41:00Z', 'I read the interviews.'),
      review,
    })
    says('The review that waits.')
    gone(['I read the interviews.'])

    // The review goes, and what was said while it held the place never says itself.
    slot.rerender({
      word: word('m2', '2026-10-06T08:41:00Z', 'I read the interviews.'),
    })
    gone(['The review that waits.', 'I read the interviews.'])
  })

  it('hides the news once its reading time has passed', () => {
    const slot = renderSlot({ note: note('2026-10-06T08:40:00Z', 'Reading the interviews.') })

    slot.rerender({ note: note('2026-10-06T08:41:00Z', 'Comparing the three interviews.') })
    says('Comparing the three interviews.')

    advanceTimers(readingMsOf('Comparing the three interviews.') + 1)

    gone(['Comparing the three interviews.'])
  })

  it('keeps the room of the news while it goes out, so that its exit is not clipped away', () => {
    const slot = renderSlot({ note: note('2026-10-06T08:40:00Z', 'Reading the interviews.') })

    slot.rerender({ note: note('2026-10-06T08:41:00Z', 'Comparing the three interviews.') })
    says('Comparing the three interviews.')

    advanceTimers(readingMsOf('Comparing the three interviews.') - swapMs)

    // What leaves is hidden from assistive technology, and still in the flow of the box.
    const leaving = screen.getByText('Comparing the three interviews.').closest('[aria-hidden]')
    expect(leaving).not.toBeNull()
    expect(leaving).not.toHaveClass('absolute')
  })

  it('stays quiet with what it saw before it was left, and shows what is newer', () => {
    const first = renderSlot()
    const seen = { note: note('2026-10-06T08:40:00Z', 'Reading the interviews.') }
    first.rerender(seen)
    says('Reading the interviews.')
    first.view.unmount()

    // The place is visited again: it knows nothing yet, then the same news arrives.
    const again = renderSlot({}, first.store)
    again.rerender(seen)
    gone(['Reading the interviews.'])

    again.rerender({ note: note('2026-10-06T08:41:00Z', 'Comparing the three interviews.') })
    says('Comparing the three interviews.')
  })

  it('keeps what a hold is reading when newer news arrives, and passes it after', () => {
    const slot = renderSlot({ note: note('2026-10-06T08:40:00Z', 'Reading the interviews.') })

    slot.rerender({ note: note('2026-10-06T08:41:00Z', 'Comparing the three interviews.') })
    says('Comparing the three interviews.')

    // A pointer rests on the note while a newer word of the agent arrives: the note it is
    // reading stays, and the word waits.
    fireEvent.pointerOver(screen.getByText('Comparing the three interviews.'))
    slot.rerender({
      word: word('m2', '2026-10-06T08:42:00Z', 'I found one conflict.'),
      note: note('2026-10-06T08:41:00Z', 'Comparing the three interviews.'),
    })
    advanceTimers(60_000)
    says('Comparing the three interviews.')
    gone(['I found one conflict.'])

    // The pointer lets go, and the word that waited takes the place.
    fireEvent.pointerOut(screen.getByText('Comparing the three interviews.'))
    says('I found one conflict.')
    gone(['Comparing the three interviews.'])
  })

  it('holds the news while a pointer rests on it, past its reading time', () => {
    const slot = renderSlot({ note: note('2026-10-06T08:40:00Z', 'Reading the interviews.') })

    slot.rerender({ note: note('2026-10-06T08:41:00Z', 'Comparing the three interviews.') })
    says('Comparing the three interviews.')

    fireEvent.pointerOver(screen.getByText('Comparing the three interviews.'))
    advanceTimers(60_000)

    expect(screen.queryByText('Comparing the three interviews.')).not.toBeNull()
  })
})
