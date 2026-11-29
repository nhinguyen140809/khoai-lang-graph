import { fireEvent, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { describe, expect, it } from 'vitest'

import { swapMs } from '@/shared/components/animation'
import { createCalloutStore, useCallout, useCalloutPublisher } from '@/shared/lib/callout'
import { readingMsOf } from '@/shared/lib/transient'
import { renderWithProviders } from '@/test/render'
import { advanceTimers, withFakeTimers } from '@/test/steps'

import { CalloutSlot } from '../CalloutSlot'

/** A piece of news, one for each id. */
const news = (id: string, content: string) => ({ id, content })

/** What holds the place, as a node. */
const holder = <p>The question that waits.</p>

/** What the place says, held as the content of a callout takes to be. */
function HeldText({ text }: { text: string }) {
  const callout = useCallout()
  return <div {...callout?.hold}>{text}</div>
}

/** The callout of a piece of news, as a caller says it. */
function calloutOf({ id, content }: ReturnType<typeof news>) {
  return { id, readMs: readingMsOf(content), content: <HeldText text={content} /> }
}

interface TestPlaceProps {
  store: ReturnType<typeof createCalloutStore>
  said: ReturnType<typeof news> | null
  holder: ReactNode
  isLive: boolean
}

/** The place with its news said into it, as a caller does: said into a callout store whose place shows it. */
function TestPlace({ store, said, holder, isLive }: TestPlaceProps) {
  useCalloutPublisher(store, said === null ? null : calloutOf(said))
  return <CalloutSlot store={store} holder={holder} isLive={isLive} />
}

/** The place, live. */
function renderSlot(
  props: Partial<Omit<TestPlaceProps, 'store'>> = {},
  store = createCalloutStore(),
) {
  // The news the place begins with is said before it shows, as the news of a loaded page is.
  if (props.said != null) store.getState().show(calloutOf(props.said))
  const view = renderWithProviders(
    <TestPlace store={store} said={null} holder={null} isLive {...props} />,
  )
  return {
    store,
    view,
    rerender: (next: Partial<Omit<TestPlaceProps, 'store'>> = {}) => {
      view.rerender(<TestPlace store={store} said={null} holder={null} isLive {...next} />)
    },
  }
}

/** A piece of news that says the work reads, and those that follow it. */
const reading = news('m1', 'Reading the interviews.')
const comparing = news('m2', 'Comparing the three interviews.')
const found = news('m3', 'I found one conflict.')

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

describe('CalloutSlot', () => {
  withFakeTimers()

  it('stays quiet with the news it begins with, which the chat has read already', () => {
    renderSlot({ said: reading })

    gone([reading.content])
  })

  it('replaces what it showed with what arrives newer', () => {
    const slot = renderSlot()
    slot.rerender({ said: reading })
    says(reading.content)

    slot.rerender({ said: found })

    says(found.content)
    gone([reading.content])
  })

  it('lets its holder take the place, and never says what was said under it', () => {
    const slot = renderSlot({ said: reading })

    slot.rerender({ said: comparing, holder })
    says('The question that waits.')
    gone([comparing.content])

    // The holder goes, and what was said while it held the place never says itself.
    slot.rerender({ said: comparing })
    gone(['The question that waits.', comparing.content])
  })

  it('hides the news once its reading time has passed', () => {
    const slot = renderSlot({ said: reading })

    slot.rerender({ said: comparing })
    says(comparing.content)

    advanceTimers(readingMsOf(comparing.content) + 1)

    gone([comparing.content])
  })

  it('keeps the room of the news while it goes out, so that its exit is not clipped away', () => {
    const slot = renderSlot({ said: reading })

    slot.rerender({ said: comparing })
    says(comparing.content)

    advanceTimers(readingMsOf(comparing.content) - swapMs)

    // What leaves is hidden from assistive technology, and still in the flow of the box.
    const leaving = screen.getByText(comparing.content).closest('[aria-hidden]')
    expect(leaving).not.toBeNull()
    expect(leaving).not.toHaveClass('absolute')
  })

  it('stays quiet with what it saw before it was left, and shows what is newer', () => {
    const first = renderSlot()
    first.rerender({ said: reading })
    says(reading.content)
    first.view.unmount()

    // The place is visited again: it knows nothing yet, then the same news arrives.
    const again = renderSlot({}, first.store)
    again.rerender({ said: reading })
    gone([reading.content])

    again.rerender({ said: comparing })
    says(comparing.content)
  })

  it('keeps what a hold is reading when newer news arrives, and passes it after', () => {
    const slot = renderSlot({ said: reading })

    slot.rerender({ said: comparing })
    says(comparing.content)

    // A pointer rests on the news while newer news arrives: what it is reading stays, and
    // the newer one waits.
    fireEvent.pointerOver(screen.getByText(comparing.content))
    slot.rerender({ said: found })
    advanceTimers(60_000)
    says(comparing.content)
    gone([found.content])

    // The pointer lets go, and the news that waited takes the place.
    fireEvent.pointerOut(screen.getByText(comparing.content))
    says(found.content)
    gone([comparing.content])
  })

  it('holds the news while a pointer rests on it, past its reading time', () => {
    const slot = renderSlot({ said: reading })

    slot.rerender({ said: comparing })
    says(comparing.content)

    fireEvent.pointerOver(screen.getByText(comparing.content))
    advanceTimers(60_000)

    expect(screen.queryByText(comparing.content)).not.toBeNull()
  })
})
