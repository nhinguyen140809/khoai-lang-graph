import { renderHook } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { advanceTimers, withFakeTimers } from '@/test/steps'

import { useCountdown } from '../useCountdown'

/** What a test changes of a count: the thing it counts for, and its pause. */
interface Counted {
  id: string | null
  isPaused: boolean
}

/** A count of one thing, whose id and pause the test changes. */
function renderCount() {
  const first: Counted = { id: 'a', isPaused: false }
  const onEnd = vi.fn()
  const view = renderHook(
    (props: Counted) => {
      useCountdown({ ...props, ms: 1000, leastAfterPauseMs: 500, onEnd })
    },
    { initialProps: first },
  )
  return { onEnd, ...view }
}

describe('useCountdown', () => {
  withFakeTimers()

  it('ends once the time has passed', () => {
    const { onEnd } = renderCount()

    advanceTimers(999)
    expect(onEnd).not.toHaveBeenCalled()
    advanceTimers(2)

    expect(onEnd).toHaveBeenCalledOnce()
  })

  it('keeps what is left through a pause, and gives it at least a moment more', () => {
    const { onEnd, rerender } = renderCount()
    advanceTimers(200)

    rerender({ id: 'a', isPaused: true })
    advanceTimers(60_000)
    rerender({ id: 'a', isPaused: false })
    advanceTimers(799)
    expect(onEnd).not.toHaveBeenCalled()
    advanceTimers(2)
    expect(onEnd).toHaveBeenCalledOnce()
  })

  it('gives the least moment when less than it is left', () => {
    const { onEnd, rerender } = renderCount()
    advanceTimers(900)

    rerender({ id: 'a', isPaused: true })
    rerender({ id: 'a', isPaused: false })
    advanceTimers(499)
    expect(onEnd).not.toHaveBeenCalled()
    advanceTimers(2)

    expect(onEnd).toHaveBeenCalledOnce()
  })

  it('starts over for a new thing, and for the same one after it counted nothing', () => {
    const { onEnd, rerender } = renderCount()
    advanceTimers(900)

    rerender({ id: 'b', isPaused: false })
    advanceTimers(900)
    rerender({ id: null, isPaused: false })
    rerender({ id: 'b', isPaused: false })
    advanceTimers(999)

    expect(onEnd).not.toHaveBeenCalled()
  })
})
