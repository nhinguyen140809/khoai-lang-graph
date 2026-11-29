import { cva } from 'class-variance-authority'
import { cn } from 'cn'
import type { ReactNode } from 'react'

import { sceneActorSize } from './scene/scene.constants'

// One that glides rests on the foot of the room of its figure; one that walks stands in its middle.
const figureRoomVariants = cva('relative flex justify-center', {
  variants: { gait: { walk: 'items-center', glide: 'items-end' } },
})

// One that glides bobs unless it keeps still; one that walks hops in step while on its way.
const figureMotionVariants = cva('', {
  variants: {
    gait: { walk: '', glide: '' },
    isStill: { true: '', false: '' },
    isWalking: { true: '', false: '' },
  },
  compoundVariants: [
    { gait: 'glide', isStill: false, className: 'motion-safe:playground-bob' },
    { gait: 'walk', isStill: false, isWalking: true, className: 'motion-safe:playground-step' },
  ],
})

interface PlaygroundActorProps {
  /** How it comes and stays: it walks in from the distance, or it glides, bobbing over its shadow. */
  gait?: 'walk' | 'glide'
  /** Whether it keeps still: it does not bob. */
  isStill?: boolean
  /** Whether it is on its way somewhere, which one that walks shows in its step. */
  isWalking?: boolean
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
  isWalking = false,
  name,
  bubble,
  bubbleSide = 'right',
  children,
}: PlaygroundActorProps) {
  return (
    <div
      data-slot="playground-actor"
      data-gait={gait}
      className="relative flex flex-col items-center gap-2 pt-44 motion-safe:animate-playground-arrive"
      style={{ width: sceneActorSize.width }}
    >
      {/* The room over its head keeps it low in the scene, near the viewer. */}
      <div
        className={figureRoomVariants({ gait })}
        style={{ width: sceneActorSize.figure, height: sceneActorSize.figure }}
      >
        <span aria-hidden className="absolute -bottom-3 h-6 w-36 playground-shadow" />
        <div className={figureMotionVariants({ gait, isStill, isWalking })}>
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
            <div
              className={cn(
                'pointer-events-auto max-w-full playground-legible @max-5xl:origin-bottom',
                bubbleSide === 'right' ? 'origin-bottom-left' : 'origin-bottom-right',
              )}
            >
              {bubble}
            </div>
          </div>
        )}
      </div>
      {/* The name keeps its size however far the actor stands. */}
      <div className="flex origin-top playground-legible justify-center">{name}</div>
    </div>
  )
}
