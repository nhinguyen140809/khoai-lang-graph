'use client'

import type { ComponentProps } from 'react'

import { fisheyeGrowth, fisheyeRangePx } from './fisheye.constants'
import type { FisheyeAxis, FisheyeLift } from './fisheye.types'
import { useFisheye } from './hooks/useFisheye'

interface FisheyeProps extends ComponentProps<'div'> {
  /** The axis the items run along; down a column by default. */
  axis?: FisheyeAxis
  /** The side the items lift to as they grow, out over the edge of the rail they sit on; they only grow around their own middle when left out. */
  lift?: FisheyeLift
  /**
   * The item that is held open, named by its `data-fisheye-key`: while one is held, it alone grows
   * and the rest of the wave rests, so an open menu has one item to sit beside.
   */
  heldKey?: string | undefined
  /** How far from the pointer an item still grows, in pixels. */
  range?: number
  /** How much an item grows under the pointer itself, as a share of its size. */
  growth?: number
}

/**
 * The magnification of the dock of macOS over a rail of items: each descendant that says
 * `data-fisheye-item` grows with the nearness of the pointer along the axis, and settles back
 * when the pointer leaves. The items keep their places and their size in the layout, so the rail
 * holds its shape and the motion is a transform alone, and the items grow past the bounds of the
 * rail freely; a rail that hugs an edge lifts its items to the side it says, the side of the
 * content they face. When the pointer rests on the rail, or an item is held by its
 * `data-fisheye-key`, the wave folds into that one item: it alone keeps its growth. Nothing grows
 * when the user asked for less motion.
 */
function Fisheye({
  axis = 'vertical',
  lift,
  heldKey,
  range = fisheyeRangePx,
  growth = fisheyeGrowth,
  className,
  onPointerMove,
  onPointerLeave,
  ...props
}: FisheyeProps) {
  const { ref, magnify, settle } = useFisheye({ axis, heldKey, range, growth })

  return (
    <div
      ref={ref}
      data-slot="fisheye"
      data-fisheye-lift={lift}
      className={className}
      onPointerMove={(event) => {
        onPointerMove?.(event)
        magnify(event)
      }}
      onPointerLeave={(event) => {
        onPointerLeave?.(event)
        settle()
      }}
      {...props}
    />
  )
}

export { Fisheye }
