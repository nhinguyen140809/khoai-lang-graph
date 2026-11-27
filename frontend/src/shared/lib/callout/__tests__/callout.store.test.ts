import { describe, expect, it } from 'vitest'

import { createCalloutStore } from '../callout.store'

describe('createCalloutStore', () => {
  it('remembers what the place saw, past what it says now', () => {
    const store = createCalloutStore()
    expect(store.getState().hasSeen('first')).toBe(false)

    store.getState().markSeen('first')
    store.getState().markSeen('second')
    store.getState().clear()

    expect(store.getState().hasSeen('first')).toBe(true)
    expect(store.getState().hasSeen('second')).toBe(true)
  })
})
