import { create } from 'zustand'

import type { CalloutState } from './callout.types'

/**
 * A store for the callouts of one place: what is said into it shows, the newest of it first. It
 * also remembers what the place has seen, for as long as the app runs, so that a place that is
 * left and visited again can tell old callouts from new ones; a reload forgets them.
 */
export function createCalloutStore() {
  return create<CalloutState>()((set, get) => ({
    callout: null,
    seenIds: new Set<string>(),
    show: (callout) => {
      set({ callout })
    },
    clear: () => {
      set({ callout: null })
    },
    markSeen: (id) => {
      if (!get().seenIds.has(id)) set({ seenIds: new Set(get().seenIds).add(id) })
    },
    hasSeen: (id) => get().seenIds.has(id),
  }))
}
