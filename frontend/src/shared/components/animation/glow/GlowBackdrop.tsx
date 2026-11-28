import { cn } from 'cn'
import type { ComponentProps } from 'react'

import { Glow } from './Glow'

type GlowSpec = Omit<ComponentProps<typeof Glow>, 'children'>

// The glows of each arrangement, so that the pages do not all have the same backdrop: the
// content of the page decides which one fits.
const arrangements = {
  /*
   * Behind a narrow column: the start page. Four pools of the hue pair of the pages, set on a
   * leaning diagonal: the two of before, a long streak under them, and a small one high on the
   * other side. Each pool comes in after the one before it and drifts at its own pace, so the
   * backdrop never looks still.
   */
  center: [
    {
      color: 'primary',
      strength: 15,
      size: 'lg',
      className: 'absolute top-2/5 left-1/2 -translate-x-3/4 -translate-y-1/2',
    },
    {
      color: 'secondary',
      strength: 20,
      size: 'md',
      entranceDelay: 300,
      motionDelay: -9000,
      className: 'absolute top-[45%] left-1/2 translate-x-1/4 -translate-y-1/2',
    },
    {
      color: 'primary',
      strength: 8,
      shape: 'streak',
      size: 'lg',
      rotate: -20,
      entrance: 'grow',
      entranceDelay: 500,
      motionDuration: 26000,
      motionDelay: -14000,
      className: 'absolute bottom-[12%] left-[18%] -translate-x-1/3 translate-y-1/3',
    },
    {
      color: 'secondary',
      strength: 10,
      shape: 'blob',
      size: 'sm',
      entranceDelay: 700,
      motionDuration: 22000,
      motionDelay: -4000,
      className: 'absolute top-[10%] right-[12%] translate-x-1/4',
    },
  ],
  // The center, mirrored to the other sides: the login.
  mirror: [
    {
      color: 'secondary',
      strength: 20,
      size: 'md',
      className: 'absolute top-1/6 left-1/2 -translate-x-3/4',
    },
    {
      color: 'primary',
      strength: 15,
      size: 'lg',
      entranceDelay: 300,
      motionDelay: -9000,
      className: 'absolute top-1/4 left-1/2 translate-x-1/4',
    },
    {
      color: 'primary',
      strength: 8,
      shape: 'streak',
      size: 'lg',
      rotate: 20,
      entrance: 'grow',
      entranceDelay: 500,
      motionDuration: 26000,
      motionDelay: -14000,
      className: 'absolute bottom-[12%] right-[18%] translate-x-1/3 translate-y-1/3',
    },
    {
      color: 'secondary',
      strength: 10,
      shape: 'blob',
      size: 'sm',
      entranceDelay: 700,
      motionDuration: 22000,
      motionDelay: -4000,
      className: 'absolute top-[10%] left-[12%] -translate-x-1/4',
    },
  ],
  /*
   * A wide half ellipse of light under the foot of the page, as tall as the page itself: it rises
   * to the middle at the most, densest at the foot. Two faint pools stand behind the one big thing
   * of the page, one on each side of it, so that its glass has colors to show through it; they
   * stay faint, for a mascot is to sit in the middle of it one day, and it, not the light, will be
   * the color of the page. Each pool drifts at its own pace.
   */
  crest: [
    {
      color: 'primary',
      shape: 'ellipse',
      width: '100vw',
      height: '100svh',
      strength: 20,
      blur: 'lg',
      entrance: 'grow',
      entranceDuration: 2000,
      motion: 'pulse',
      motionDuration: 9000,
      className: 'absolute bottom-0 left-1/2 -translate-x-1/2 translate-y-1/2',
    },
    // The yellow of the secondary color is light, so its pool takes more strength than the blue
    // one to read the same, and a tighter blur that keeps a core.
    {
      color: 'secondary',
      strength: 16,
      shape: 'blob',
      size: 'md',
      blur: 'lg',
      rotate: -12,
      entranceDelay: 400,
      motionDuration: 24000,
      motionDelay: -8000,
      className: 'absolute top-[34%] left-[26%] -translate-x-1/2',
    },
    {
      color: 'primary',
      strength: 8,
      shape: 'circle',
      size: 'md',
      blur: 'xl',
      entranceDelay: 700,
      motionDuration: 20000,
      motionDelay: -14000,
      className: 'absolute top-[42%] right-[24%] translate-x-1/2',
    },
  ],
  // At two opposite corners, large and far apart: a page whose content is wide, such as two cards.
  corners: [
    {
      color: 'primary',
      strength: 15,
      shape: 'ellipse',
      size: 'xl',
      blur: 'xl',
      rotate: -15,
      className: 'absolute top-0 left-0 -translate-x-1/3 -translate-y-1/4',
    },
    {
      color: 'secondary',
      strength: 20,
      shape: 'blob',
      size: 'xl',
      blur: 'xl',
      rotate: 20,
      entranceDelay: 300,
      motionDelay: -11000,
      motionDuration: 22000,
      className: 'absolute right-0 bottom-0 translate-x-1/4 translate-y-1/4',
    },
  ],
} as const satisfies Record<string, readonly GlowSpec[]>

interface GlowBackdropProps {
  /** The arrangement of the glows; `center` by default. */
  arrangement?: keyof typeof arrangements
  className?: string
}

/**
 * Soft glows of the primary and the secondary color, behind a page: the page that holds it is
 * `relative isolate` and has a background of its own, which the grain blends with, and the glows stay behind what it shows. They are a backdrop and no more, so
 * keep the text on a card or a field that has a fill of its own. The page that holds it clips what
 * goes past its edge, and the backdrop clips the sides only, so that a glow is not cut off at the
 * foot of a backdrop that has a height. A fine grain lies over the glows, so that a faint color
 * does not show steps. It covers the page; give it a height, with `bottom-auto`,
 * to keep the glows at the top of a page that scrolls.
 */
export function GlowBackdrop({ arrangement = 'center', className }: GlowBackdropProps) {
  return (
    <>
      <div
        aria-hidden
        className={cn('pointer-events-none absolute inset-0 -z-10 overflow-x-clip', className)}
      >
        {arrangements[arrangement].map((glow, index) => (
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
