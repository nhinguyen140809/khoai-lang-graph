import { renderHook } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { createCalloutStore } from '../../callout.store'
import type { Callout } from '../../callout.types'
import { useCalloutPublisher } from '../useCalloutPublisher'

/** A callout of its own id. */
const callout = (id: string): Callout => ({ id, readMs: 1000, content: id })

/** A publisher into a store of its own, saying what it is given. */
function renderPublisher(first: Callout | null) {
  const store = createCalloutStore()
  const view = renderHook(
    ({ said }) => {
      useCalloutPublisher(store, said)
    },
    { initialProps: { said: first } },
  )
  return { store, ...view }
}

describe('useCalloutPublisher', () => {
  it('says the callout into the store, and the newer one in its place', () => {
    const first = callout('first')
    const second = callout('second')
    const { store, rerender } = renderPublisher(first)
    expect(store.getState().callout).toBe(first)

    rerender({ said: second })

    expect(store.getState().callout).toBe(second)
  })

  it('leaves the store with nothing when there is nothing to say', () => {
    const { store, rerender } = renderPublisher(callout('first'))

    rerender({ said: null })

    expect(store.getState().callout).toBeNull()
  })

  it('leaves the store with nothing once the caller goes', () => {
    const { store, unmount } = renderPublisher(callout('first'))

    unmount()

    expect(store.getState().callout).toBeNull()
  })
})
