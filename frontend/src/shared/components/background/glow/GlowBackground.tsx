import { cn } from 'cn'

import { Glow } from '@/shared/components/animation'

import { glowArrangements } from './glow-arrangements.constants'

interface GlowBackgroundProps {
  /** The arrangement of the glows; `center` by default. */
  arrangement?: keyof typeof glowArrangements
  /** The classes of both layers, such as a height to keep the glows at the top of a page that scrolls. */
  className?: string
}

/**
 * Soft glows of the primary and the secondary color, behind a page: give it to a `BackgroundArea`,
 * which stacks the glows behind what it shows and has a background of its own, which the grain
 * blends with. They are a background and no more, so keep the text on a card or a field that has a
 * fill of its own. The area clips what goes past its edge, and the glows are clipped at the sides
 * only, so that one is not cut off at the foot of a background that has a height. A fine grain lies
 * over the glows, so that a faint color does not show steps. It covers the area; give it a height,
 * with `bottom-auto`, to keep the glows at the top of a page that scrolls.
 */
export function GlowBackground({ arrangement = 'center', className }: GlowBackgroundProps) {
  return (
    <>
      <div
        aria-hidden
        className={cn('pointer-events-none absolute inset-0 -z-10 overflow-x-clip', className)}
      >
        {glowArrangements[arrangement].map((glow, index) => (
          <Glow key={index} {...glow} />
        ))}
      </div>
      {/* The grain is a layer of its own beside the glows, not inside them, so that it blends with the
          page under the glows as well and does not tint them. */}
      <div
        aria-hidden
        className={cn('pointer-events-none absolute inset-0 -z-10 noise', className)}
      />
    </>
  )
}
