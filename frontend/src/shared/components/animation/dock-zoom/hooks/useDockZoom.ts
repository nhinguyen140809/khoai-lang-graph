'use client'

import { useLayoutEffect, useRef, useState } from 'react'

import { elementById } from '@/shared/lib/viewport'

/** Where a dock zoom comes from: how far the element it grows out of sits from the content's own place, and how small the content ends beside it. */
export interface DockZoomFrom {
  x: string
  y: string
  scale: string
}

/**
 * The place the content of a dock zoom grows out of and goes back into: measured when the content
 * turns, from the element that `originId` names, so the move follows wherever that element has
 * gone. The measuring runs before the browser paints, so the first frame of the motion is the
 * content in the place of that element. It reads null until it has measured, and when the element
 * is not there at all, so the caller can hold the motion until then.
 */
export function useDockZoom(isPresent: boolean, originId: string) {
  const ref = useRef<HTMLDivElement>(null)
  const [from, setFrom] = useState<DockZoomFrom | null>(null)

  useLayoutEffect(() => {
    const own = ref.current
    const origin = elementById(originId)
    if (own === null || origin === null) return
    const ownRect = own.getBoundingClientRect()
    const originRect = origin.getBoundingClientRect()
    // The content ends with its centre on the centre of the element it grows out of, and no
    // wider than it; a content already smaller than that element only moves.
    const x = originRect.x + originRect.width / 2 - (ownRect.x + ownRect.width / 2)
    const y = originRect.y + originRect.height / 2 - (ownRect.y + ownRect.height / 2)
    const ratio = ownRect.width > 0 ? originRect.width / ownRect.width : 1
    const scale = Math.min(Math.max(ratio, 0.05), 1)
    setFrom({ x: `${String(x)}px`, y: `${String(y)}px`, scale: String(scale) })
  }, [isPresent, originId])

  return { ref, from }
}
