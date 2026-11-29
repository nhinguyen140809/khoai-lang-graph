import { cn } from 'cn'
import type { ReactNode } from 'react'

interface PlaygroundActorProps {
  /** How it comes and stays: it walks in from the distance, or it glides, bobbing over its shadow. */
  gait?: 'walk' | 'glide'
  /** Whether it keeps still: it does not bob. */
  isStill?: boolean
  /** Its name, under its feet. */
  name?: ReactNode
  /** What it says now, beside its head. */
  bubble?: ReactNode
  /** The side that what it says stands at: the one that is free. */
  bubbleSide?: 'left' | 'right'
  /** The figure itself, such as a face of the largest size, which is drawn twice as large. */
  children: ReactNode
}

/**
 * One actor of the playground, large and close to the viewer: its figure over its shadow, with its
 * name under it and what it says at an upper corner of it; in a narrow `@container`, over its head.
 * A figure that glides, a head with no body, is drawn larger, so that it weighs as much as one that
 * walks. It comes in from the distance when it first shows, unless the user asked for less motion.
 */
export function PlaygroundActor({
  gait = 'walk',
  isStill = false,
  name,
  bubble,
  bubbleSide = 'right',
  children,
}: PlaygroundActorProps) {
  return (
    <div
      data-slot="playground-actor"
      data-gait={gait}
      className="relative flex w-52 flex-col items-center gap-2 pt-44 motion-safe:animate-playground-arrive"
    >
      {/* The room over its head keeps it low in the scene, near the viewer. */}
      <div
        className={cn(
          'relative flex size-40 justify-center',
          gait === 'glide' ? 'items-end' : 'items-center',
        )}
      >
        <span aria-hidden className="absolute -bottom-3 h-6 w-36 playground-shadow" />
        <div className={cn(gait === 'glide' && !isStill && 'motion-safe:animate-playground-bob')}>
          <div className="flex playground-figure">{children}</div>
        </div>
        {bubble !== undefined && (
          <div
            data-slot="playground-bubble"
            data-side={bubbleSide}
            className={cn(
              'absolute bottom-4/5 z-10 flex w-64 max-sm:w-52 @max-5xl:right-auto @max-5xl:bottom-full @max-5xl:left-1/2 @max-5xl:mx-0 @max-5xl:mb-4 @max-5xl:w-72 @max-5xl:-translate-x-1/2 @max-5xl:justify-center',
              bubbleSide === 'right' ? 'left-full ml-2' : 'right-full mr-2 justify-end',
            )}
          >
            <div className="pointer-events-auto max-w-full">{bubble}</div>
          </div>
        )}
      </div>
      {name}
    </div>
  )
}
