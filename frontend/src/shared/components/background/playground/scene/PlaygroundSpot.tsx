'use client'

import type { CSSProperties, ReactNode } from 'react'

import { placeOf } from './projection.utils'
import type { SceneSpot } from './scene.types'

/**
 * Puts what it holds on a cell of the ground, as large and as high as that cell is seen, in front
 * of what stands farther; a new cell is walked to, over the time of the walk. It goes in a
 * `PlaygroundScene`, whose middle and foot its cell is measured from.
 */
export function PlaygroundSpot({ spot, children }: { spot: SceneSpot; children: ReactNode }) {
  const { x, y, scale, order } = placeOf(spot.cell)

  return (
    <div
      data-slot="playground-spot"
      data-column={spot.cell.column}
      data-row={spot.cell.row}
      className="col-start-1 row-start-1 origin-bottom transition-transform ease-in-out motion-reduce:transition-none"
      style={
        {
          zIndex: order,
          transitionDuration: `${String(spot.walkMs)}ms`,
          transform: `translate(${String(x)}px, ${String(y)}px) scale(${String(scale)})`,
          // What is read on the actor undoes the depth over the same walk (`playground-legible`).
          '--playground-depth': scale,
          '--playground-walk': `${String(spot.walkMs)}ms`,
        } as CSSProperties
      }
    >
      {children}
    </div>
  )
}
