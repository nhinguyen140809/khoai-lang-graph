'use client'

import { type ReactNode, useEffect } from 'react'

import { DirectionalSwap, swapMs, usePresence } from '@/shared/components/animation'
import { CalloutProvider, type CalloutStore } from '@/shared/lib/callout'
import { useTransientShow } from '@/shared/lib/transient'

interface CalloutSlotProps {
  /** The callouts of the place, the newest of which it shows. */
  store: CalloutStore
  /** Whether callouts show now: what is said while they do not never shows afterwards. */
  isLive: boolean
  /** What holds the place while it is there, such as a question that waits; no callout shows then. */
  holder?: ReactNode
  className?: string
}

/**
 * One place where one thing shows at a time: its holder while it has one, else the callout said
 * into its store. What arrives shows and what showed before goes out with a slide, the newer
 * passing the older; what was said while nothing was live never says itself afterwards, and neither
 * does what the place saw before it was left and visited again. A callout, but never the holder,
 * stays only for as long as it reads, held by a pointer resting on it or a focus within it; while
 * it is held, what arrives waits, for only the newest of what waited shows once the hold lets go.
 * Its content reads what holds and dismisses it from `useCallout`.
 */
export function CalloutSlot({ store, isLive, holder = null, className }: CalloutSlotProps) {
  const callout = store((state) => state.callout)
  const hasSeen = store((state) => state.hasSeen)
  const markSeen = store((state) => state.markSeen)
  const show = useTransientShow<ReactNode>(isLive && holder === null, callout, { hasSeen })
  // Whatever reaches the place is seen, whether it showed or the place was not live.
  const calloutId = callout?.id
  useEffect(() => {
    if (calloutId !== undefined) markSeen(calloutId)
  }, [calloutId, markSeen])
  const shown = holder === null && show.isShown ? show.shown : null
  const key = holder !== null ? 'holder' : (shown?.id ?? 'quiet')
  // The place stays in the page while its content goes out, and leaves when it has gone, so that
  // what is around it keeps still when nothing is said.
  const isMounted = usePresence(key !== 'quiet', swapMs)
  if (!isMounted) return null

  return (
    // Going quiet, nothing new gives the box its size, so what leaves keeps it until it is gone:
    // taken out of the flow, it would be clipped away at once.
    <DirectionalSwap swapKey={key} mode={key === 'quiet' ? 'wait' : 'sync'} className={className}>
      {holder ??
        (shown !== null && <CalloutProvider value={show}>{shown.content}</CalloutProvider>)}
    </DirectionalSwap>
  )
}
