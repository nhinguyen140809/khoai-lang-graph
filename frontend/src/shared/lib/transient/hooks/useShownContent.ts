'use client'

import { useState } from 'react'

import type { TransientItem } from '../transient.types'

interface ShownContentOptions<Content> {
  isLive: boolean
  item: TransientItem<Content> | null
  /** Asked as content arrives: what it answers true for was seen before and never shows. */
  hasSeen: (id: string) => boolean
  isHeld: boolean
  release: () => void
}

/**
 * What shows: what a hold keeps while it lasts, else the newest content, else nothing at all.
 */
function shownOf<Content>(
  isShown: boolean,
  isHeld: boolean,
  frozen: TransientItem<Content> | null,
  item: TransientItem<Content> | null,
): TransientItem<Content> | null {
  if (!isShown) return null
  if (isHeld) return frozen
  return item
}

/**
 * Which content shows, following it as it comes: what arrives while the show is live shows; what
 * the show begins with never shows, for it was read where it came from; what goes away, or nothing
 * being live, closes the show and lets the hold go with it. A hold takes what shows at the moment
 * it begins and keeps it for as long as it lasts: what arrives under it waits, and only the newest
 * of what waited shows once it lets go. Content that was seen before never shows, and closes what
 * shows in its favor.
 */
export function useShownContent<Content>({
  isLive,
  item,
  hasSeen,
  isHeld,
  release,
}: ShownContentOptions<Content>) {
  const [isShown, setIsShown] = useState(false)
  const [knownId, setKnownId] = useState<string | null | undefined>(undefined)
  /** What shows while a hold keeps it, taken at the moment the hold began. */
  const [frozen, setFrozen] = useState<TransientItem<Content> | null>(null)
  const [wasHeld, setWasHeld] = useState(false)
  const id = item === null ? null : item.id

  if (isHeld !== wasHeld) {
    setWasHeld(isHeld)
    if (isHeld) setFrozen(item)
  }

  if (!isLive || id === null) {
    if (knownId !== (isLive ? null : undefined)) {
      setKnownId(isLive ? null : undefined)
      setFrozen(null)
      if (isHeld) release()
      if (isShown) setIsShown(false)
    }
  } else if (id !== knownId) {
    if (knownId !== undefined && !isHeld) setIsShown(!hasSeen(id))
    setKnownId(id)
  }

  const hide = () => {
    setIsShown(false)
  }
  return { isShown, hide, shown: shownOf(isShown, isHeld, frozen, item) }
}
