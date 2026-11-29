import type { ReactNode } from 'react'

/**
 * The ground of a scene, which holds the spots of its actors: all of them in one cell, from the
 * middle of its foot, so that it is as high as the highest of them.
 */
export function PlaygroundScene({ children }: { children: ReactNode }) {
  return (
    <div data-slot="playground-scene" className="grid w-full items-end justify-items-center">
      {children}
    </div>
  )
}
