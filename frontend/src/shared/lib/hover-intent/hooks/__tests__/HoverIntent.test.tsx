import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { advanceTimers, withFakeTimers } from '@/test/steps'

import { useHoverIntent } from '../useHoverIntent'

/** A trigger and what it opens, which says each change of its opening. */
function Menu({ onOpenChange }: { onOpenChange: (isOpen: boolean) => void }) {
  const hover = useHoverIntent({ onOpenChange, openMs: 300, closeMs: 200 })
  return (
    <>
      <button type="button" {...hover.trigger}>
        trigger
      </button>
      <div data-testid="surface" {...hover.surface} />
    </>
  )
}

/** Moves a pointer of a kind onto an element, or off it. */
const enter = (element: HTMLElement, pointerType = 'mouse') => {
  fireEvent.pointerOver(element, { pointerType })
}
const leave = (element: HTMLElement, pointerType = 'mouse') => {
  fireEvent.pointerOut(element, { pointerType })
}

describe('useHoverIntent', () => {
  withFakeTimers()

  it('opens after a mouse rests on the trigger, and closes a moment after it leaves', () => {
    const onOpenChange = vi.fn()
    render(<Menu onOpenChange={onOpenChange} />)
    const trigger = screen.getByRole('button')

    enter(trigger)
    advanceTimers(299)
    expect(onOpenChange).not.toHaveBeenCalled()
    advanceTimers(2)
    expect(onOpenChange).toHaveBeenLastCalledWith(true)

    leave(trigger)
    advanceTimers(201)
    expect(onOpenChange).toHaveBeenLastCalledWith(false)
  })

  it('stays open while the mouse crosses onto what it opened', () => {
    const onOpenChange = vi.fn()
    render(<Menu onOpenChange={onOpenChange} />)

    leave(screen.getByRole('button'))
    advanceTimers(100)
    enter(screen.getByTestId('surface'))
    advanceTimers(1000)

    expect(onOpenChange).not.toHaveBeenCalled()
  })

  it.each(['touch', 'pen'])('leaves a tap of a %s to the click of the trigger', (pointerType) => {
    const onOpenChange = vi.fn()
    render(<Menu onOpenChange={onOpenChange} />)
    const trigger = screen.getByRole('button')

    enter(trigger, pointerType)
    leave(trigger, pointerType)
    advanceTimers(1000)

    expect(onOpenChange).not.toHaveBeenCalled()
  })

  it('does nothing more once its caller is gone', () => {
    const onOpenChange = vi.fn()
    const view = render(<Menu onOpenChange={onOpenChange} />)

    enter(screen.getByRole('button'))
    view.unmount()
    advanceTimers(1000)

    expect(onOpenChange).not.toHaveBeenCalled()
  })
})
