import type { ReactNode } from 'react'

import type { TransientItem } from '@/shared/lib/transient'

/** What one place says: a piece of content that shows for as long as it reads. */
export type Callout = TransientItem<ReactNode>

/** The state of a store of callouts: the one that shows, what may be said into it, and what was seen. */
export interface CalloutState {
  /** The newest callout said into the store; it is the one that shows. */
  callout: Callout | null
  show: (callout: Callout) => void
  clear: () => void
  /** The ids of the callouts the place has seen. */
  seenIds: ReadonlySet<string>
  markSeen: (id: string) => void
  hasSeen: (id: string) => boolean
}

/** The hook of the store of a place of callouts, as `create` of zustand gives it: it reads from the state. */
export type CalloutStore = <T>(select: (state: CalloutState) => T) => T
