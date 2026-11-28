'use client'

import { readDepartMs } from '../reading.constants'
import type { TransientItem, TransientShow } from '../transient.types'
import { useCountdown } from './useCountdown'
import { useHold } from './useHold'
import { useShownContent } from './useShownContent'

/**
 * The show of a piece of content that stays only for as long as it takes to read it, the way a
 * toast passes by. What arrives while the show is live shows (`useShownContent`) and is timed by
 * how long it reads (`useCountdown`). The time freezes while a hold (a pointer resting on what
 * shows, or a focus within it, `useHold`) lasts, and runs with at least a moment more when it
 * ends. While nothing is live, nothing shows and nothing is known, so that what was said then
 * never says itself afterwards. The Escape key closes the show at once, until new content arrives.
 * A place that remembers what it has shown says so with `hasSeen`: what it answers true for never
 * shows.
 */
export function useTransientShow<Content>(
  isLive: boolean,
  item: TransientItem<Content> | null,
  { hasSeen = () => false }: { hasSeen?: (id: string) => boolean } = {},
): TransientShow<Content> {
  const { isHeld, hold, release } = useHold()
  const { isShown, hide, shown } = useShownContent({ isLive, item, hasSeen, isHeld, release })
  useCountdown({
    id: shown === null ? null : shown.id,
    ms: shown === null ? 0 : shown.readMs,
    isPaused: isHeld,
    leastAfterPauseMs: readDepartMs,
    onEnd: hide,
  })

  return {
    shown,
    isShown,
    hold,
    dismiss: () => {
      release()
      hide()
    },
  }
}
