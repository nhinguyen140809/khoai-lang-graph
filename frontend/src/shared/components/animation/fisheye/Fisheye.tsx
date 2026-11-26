'use client'

import type { ComponentProps, PointerEvent } from 'react'
import { useRef } from 'react'

import { usePrefersReducedMotion } from '@/shared/lib/viewport'

import { fisheyeGrowth, fisheyeRangePx } from './fisheye.constants'
import { fisheyeScale } from './fisheye.utils'

/** How a fisheye runs: down a column of items, or across a row. */
type FisheyeAxis = 'vertical' | 'horizontal'

/** How each axis of a fisheye reads: the place of an item along it, and the place of the pointer. */
const fisheyeAxes = {
  vertical: {
    centerOf: (rect: DOMRect) => rect.top + rect.height / 2,
    focusOf: (event: PointerEvent<HTMLDivElement>) => event.clientY,
  },
  horizontal: {
    centerOf: (rect: DOMRect) => rect.left + rect.width / 2,
    focusOf: (event: PointerEvent<HTMLDivElement>) => event.clientX,
  },
} as const

interface FisheyeProps extends ComponentProps<'div'> {
  /** The axis the items run along; down a column by default. */
  axis?: FisheyeAxis
  /** How far from the pointer an item still grows, in pixels. */
  range?: number
  /** How much an item grows under the pointer itself, as a share of its size. */
  growth?: number
}

/**
 * The magnification of the dock of macOS over a rail of items: each descendant that says
 * `data-fisheye-item` grows with the nearness of the pointer along the axis, and settles back
 * when the pointer leaves. The items keep their places, so the rail keeps its shape; the fisheye
 * itself says nothing of layout, for the rail owns it. Nothing grows when the user asked for less
 * motion.
 */
function Fisheye({
  axis = 'vertical',
  range = fisheyeRangePx,
  growth = fisheyeGrowth,
  className,
  onPointerMove,
  onPointerLeave,
  ...props
}: FisheyeProps) {
  const ref = useRef<HTMLDivElement>(null)
  const isReduced = usePrefersReducedMotion()
  const { centerOf, focusOf } = fisheyeAxes[axis]

  // The scale of every item, from the place of the pointer among them.
  const scaleItems = (focus: number) => {
    const items = [...(ref.current?.querySelectorAll<HTMLElement>('[data-fisheye-item]') ?? [])]
    // Every place is read before any scale is written, for a read between writes would force the
    // browser to recalculate the layout once for each item.
    const scaled = items.map((item) => {
      const center = centerOf(item.getBoundingClientRect())
      return { item, scale: fisheyeScale(Math.abs(focus - center), range, growth) }
    })
    for (const { item, scale } of scaled) {
      item.style.setProperty('--fisheye-scale', String(scale))
    }
  }
  const magnify = (event: PointerEvent<HTMLDivElement>) => {
    if (!isReduced) scaleItems(focusOf(event))
    onPointerMove?.(event)
  }
  const settle = (event: PointerEvent<HTMLDivElement>) => {
    for (const item of ref.current?.querySelectorAll<HTMLElement>('[data-fisheye-item]') ?? []) {
      item.style.setProperty('--fisheye-scale', '1')
    }
    onPointerLeave?.(event)
  }

  return (
    <div
      ref={ref}
      data-slot="fisheye"
      className={className}
      onPointerMove={magnify}
      onPointerLeave={settle}
      {...props}
    />
  )
}

export { Fisheye }
