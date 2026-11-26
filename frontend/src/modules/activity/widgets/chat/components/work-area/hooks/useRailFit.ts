'use client'

import { useLayoutEffect, useState } from 'react'

import { useViewportHeight } from '@/shared/lib/viewport'

import type { RailFit } from '../work-area.types'
import { railFitOf, topOfPage } from '../work-area.utils'

const wholeRail: RailFit = { scale: 1, maxLength: null }

/**
 * Fits the rail of the agents to the window, as the dock of macOS shrinks its icons to fit
 * (`railFitOf`). Give `surfaceRef` to the rail, `scrollerRef` to the box inside it that scrolls
 * once the rail cannot shrink further, and `contentRef` to what that box holds. The length is read
 * from the content and what the rail adds around the box, none of which a scale or a scroll
 * changes, so the fit never feeds back into itself.
 */
export function useRailFit() {
  const viewportHeight = useViewportHeight()
  const [surface, surfaceRef] = useState<HTMLDivElement | null>(null)
  const [scroller, scrollerRef] = useState<HTMLDivElement | null>(null)
  const [content, contentRef] = useState<HTMLDivElement | null>(null)
  const [size, setSize] = useState<{ top: number; length: number } | null>(null)

  // The length follows the rail as it grows and shrinks; the top follows the place of the stack;
  // both follow the window.
  useLayoutEffect(() => {
    if (surface === null || scroller === null || content === null) return
    const measure = () => {
      setSize({
        top: topOfPage(surface),
        length: surface.offsetHeight - scroller.offsetHeight + content.offsetHeight,
      })
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(surface)
    observer.observe(content)
    return () => {
      observer.disconnect()
    }
  }, [surface, scroller, content, viewportHeight])

  const fit =
    size === null || viewportHeight === null ? wholeRail : railFitOf({ viewportHeight, ...size })
  return { surfaceRef, scrollerRef, contentRef, ...fit }
}
