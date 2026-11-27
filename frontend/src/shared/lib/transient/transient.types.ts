import type { FocusEvent } from 'react'

/** What holds a text that shows for a while: a pointer resting on it, or a focus within it. */
export interface TransientHold {
  onPointerEnter: () => void
  onPointerLeave: () => void
  onFocus: () => void
  onBlur: (event: FocusEvent) => void
}

/** One piece of content that shows for a while: what it is, how long it reads, and itself. */
export interface TransientItem<Content> {
  id: string
  readMs: number
  content: Content
}

/** The show of a piece of content that stays only for a while: what it shows, what holds it, and how it leaves at once. */
export interface TransientShow<Content> {
  /** The content that shows: the newest, unless a hold keeps the one it is reading. */
  shown: TransientItem<Content> | null
  isShown: boolean
  hold: TransientHold
  dismiss: () => void
}
