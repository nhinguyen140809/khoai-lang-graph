'use client'

import { useLayoutEffect } from 'react'

import type { Callout, CalloutStore } from '../callout.types'

/**
 * Says the callout into the store whenever it changes, while the caller is mounted: what the
 * store then holds is the newest that was said, and nothing once the caller goes.
 */
export function useCalloutPublisher(store: CalloutStore, callout: Callout | null) {
  const show = store((state) => state.show)
  const clear = store((state) => state.clear)

  useLayoutEffect(() => {
    if (callout === null) clear()
    else show(callout)
  }, [callout, show, clear])

  // Apart from the saying above, so that a change replaces the callout with no gap between.
  useLayoutEffect(() => clear, [clear])
}
