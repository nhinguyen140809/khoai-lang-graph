import { fireEvent, render, screen } from '@testing-library/react'
import { Activity } from 'react'
import { describe, expect, it } from 'vitest'

import { advanceTimers, withFakeTimers } from '@/test/steps'

import { useTransientShow } from '../useTransientShow'

/**
 * The show under test, on a page: it says whether it is on, holds by its own elements, and leaves
 * at once when its button says so.
 */
function Show({
  isLive,
  id,
  readMs,
  seen = [],
}: {
  isLive: boolean
  id: string | null
  readMs: number
  /** The ids of the content seen before. */
  seen?: string[]
}) {
  const show = useTransientShow(
    isLive,
    id === null ? null : { id, readMs, content: `said-${id}` },
    { hasSeen: (asked) => seen.includes(asked) },
  )
  return (
    <div
      data-testid="show"
      data-shown={show.isShown}
      data-id={show.shown?.id ?? ''}
      data-text={show.shown === null ? '' : show.shown.content}
      {...show.hold}
    >
      <button type="button" onClick={show.dismiss}>
        leave
      </button>
      <a href="#other">other</a>
    </div>
  )
}

/** Whether the show of the page is on, and what it shows. */
const isOn = () => screen.getByTestId('show').getAttribute('data-shown') === 'true'
const shows = () => screen.getByTestId('show').getAttribute('data-id')
const says = () => screen.getByTestId('show').getAttribute('data-text')

describe('useTransientShow', () => {
  withFakeTimers()

  it('never shows the content it begins with, for the chat has read it already', () => {
    render(<Show isLive id="a" readMs={1000} />)

    expect(isOn()).toBe(false)
  })

  it('shows what arrives, and hides it once its reading time has passed', () => {
    const view = render(<Show isLive id="a" readMs={1000} />)
    view.rerender(<Show isLive id="b" readMs={1000} />)
    expect(isOn()).toBe(true)

    advanceTimers(999)
    expect(isOn()).toBe(true)

    advanceTimers(2)
    expect(isOn()).toBe(false)
  })

  it('never shows what was seen before, and closes what shows in its favor', () => {
    const view = render(<Show isLive id={null} readMs={1000} seen={['b']} />)
    view.rerender(<Show isLive id="b" readMs={1000} seen={['b']} />)
    expect(isOn()).toBe(false)

    view.rerender(<Show isLive id="c" readMs={1000} seen={['b']} />)
    expect(isOn()).toBe(true)

    view.rerender(<Show isLive id="b" readMs={1000} seen={['b']} />)
    expect(isOn()).toBe(false)
  })

  it('runs what is left of the reading time once its page is hidden and shown again', () => {
    const page = (mode: 'visible' | 'hidden', id: string) => (
      <Activity mode={mode}>
        <Show isLive id={id} readMs={1000} />
      </Activity>
    )
    const view = render(page('visible', 'a'))
    view.rerender(page('visible', 'b'))

    view.rerender(page('hidden', 'b'))
    view.rerender(page('visible', 'b'))
    expect(isOn()).toBe(true)
    advanceTimers(1001)

    expect(isOn()).toBe(false)
  })

  it('closes at once when it is dismissed', () => {
    const view = render(<Show isLive id="a" readMs={1000} />)
    view.rerender(<Show isLive id="b" readMs={1000} />)

    fireEvent.click(screen.getByRole('button', { name: 'leave' }))

    expect(isOn()).toBe(false)
  })

  it('holds what a pointer rests on, and hides it a moment after the pointer leaves', () => {
    const view = render(<Show isLive id="a" readMs={1000} />)
    view.rerender(<Show isLive id="b" readMs={1000} />)

    // The reading time freezes while the pointer rests on the show, however long it stays.
    fireEvent.pointerOver(screen.getByTestId('show'))
    advanceTimers(60_000)
    expect(isOn()).toBe(true)

    // After the pointer leaves, a moment more stays, and then it goes.
    fireEvent.pointerOut(screen.getByTestId('show'))
    advanceTimers(1999)
    expect(isOn()).toBe(true)

    advanceTimers(2)
    expect(isOn()).toBe(false)
  })

  it('holds what a focus is within, and hides it a moment after the focus goes out', () => {
    const view = render(<Show isLive id="a" readMs={1000} />)
    view.rerender(<Show isLive id="b" readMs={1000} />)

    fireEvent.focus(screen.getByTestId('show'))
    advanceTimers(60_000)
    expect(isOn()).toBe(true)

    fireEvent.blur(screen.getByTestId('show'))
    advanceTimers(1999)
    expect(isOn()).toBe(true)

    advanceTimers(2)
    expect(isOn()).toBe(false)
  })

  it('keeps a focus held while a pointer passes over', () => {
    const view = render(<Show isLive id="a" readMs={1000} />)
    view.rerender(<Show isLive id="b" readMs={1000} />)
    fireEvent.focus(screen.getByRole('button', { name: 'leave' }))
    view.rerender(<Show isLive id="c" readMs={1000} />)

    fireEvent.pointerOver(screen.getByTestId('show'))
    fireEvent.pointerOut(screen.getByTestId('show'))

    expect(shows()).toBe('b')
  })

  it('stays held while the focus moves between its parts, and lets go once it leaves', () => {
    const view = render(<Show isLive id="a" readMs={1000} />)
    view.rerender(<Show isLive id="b" readMs={1000} />)
    const button = screen.getByRole('button', { name: 'leave' })
    fireEvent.focus(button)
    view.rerender(<Show isLive id="c" readMs={1000} />)

    fireEvent.blur(button, { relatedTarget: screen.getByRole('link') })
    expect(shows()).toBe('b')

    fireEvent.blur(screen.getByRole('link'), { relatedTarget: document.body })
    expect(shows()).toBe('c')
  })

  it('closes what goes away, and shows what arrives after it again', () => {
    const view = render(<Show isLive id="a" readMs={1000} />)
    view.rerender(<Show isLive id="b" readMs={1000} />)
    expect(isOn()).toBe(true)

    view.rerender(<Show isLive id={null} readMs={1000} />)
    expect(isOn()).toBe(false)

    view.rerender(<Show isLive id="c" readMs={1000} />)
    expect(isOn()).toBe(true)
  })

  it('keeps quiet what was said while nothing was live, and never says it afterwards', () => {
    const view = render(<Show isLive={false} id="a" readMs={1000} />)
    view.rerender(<Show isLive={false} id="b" readMs={1000} />)
    expect(isOn()).toBe(false)

    view.rerender(<Show isLive id="b" readMs={1000} />)
    expect(isOn()).toBe(false)

    view.rerender(<Show isLive id="c" readMs={1000} />)
    expect(isOn()).toBe(true)
  })

  it('keeps what a hold is reading when new content arrives, and shows it once the hold lets go', () => {
    const view = render(<Show isLive id="a" readMs={1000} />)
    view.rerender(<Show isLive id="b" readMs={1000} />)
    expect(isOn()).toBe(true)

    // What arrives under the hold waits: what is being read stays, its time frozen.
    fireEvent.pointerOver(screen.getByTestId('show'))
    view.rerender(<Show isLive id="c" readMs={1500} />)
    expect(shows()).toBe('b')
    expect(says()).toBe('said-b')
    advanceTimers(60_000)
    expect(shows()).toBe('b')
    expect(says()).toBe('said-b')

    // The hold lets go, and what arrived shows, with its whole reading time.
    fireEvent.pointerOut(screen.getByTestId('show'))
    expect(shows()).toBe('c')
    advanceTimers(1499)
    expect(isOn()).toBe(true)
    advanceTimers(2)
    expect(isOn()).toBe(false)
  })

  it('shows only the newest of what arrived under a hold, once it lets go', () => {
    const view = render(<Show isLive id="a" readMs={1000} />)
    view.rerender(<Show isLive id="b" readMs={1000} />)

    fireEvent.pointerOver(screen.getByTestId('show'))
    view.rerender(<Show isLive id="c" readMs={1000} />)
    view.rerender(<Show isLive id="d" readMs={1000} />)
    expect(shows()).toBe('b')

    fireEvent.pointerOut(screen.getByTestId('show'))

    expect(shows()).toBe('d')
  })

  it('keeps quiet what arrived under a hold once nothing is live anymore', () => {
    const view = render(<Show isLive id="a" readMs={1000} />)
    view.rerender(<Show isLive id="b" readMs={1000} />)
    fireEvent.pointerOver(screen.getByTestId('show'))

    view.rerender(<Show isLive id="c" readMs={1000} />)
    view.rerender(<Show isLive={false} id="c" readMs={1000} />)
    expect(isOn()).toBe(false)

    view.rerender(<Show isLive id="c" readMs={1000} />)
    expect(isOn()).toBe(false)

    view.rerender(<Show isLive id="d" readMs={1000} />)
    expect(isOn()).toBe(true)
  })

  it('closes what it showed when nothing is live anymore', () => {
    const view = render(<Show isLive id="a" readMs={1000} />)
    view.rerender(<Show isLive id="b" readMs={1000} />)
    expect(isOn()).toBe(true)

    view.rerender(<Show isLive={false} id="b" readMs={1000} />)

    expect(isOn()).toBe(false)
  })
})
