import type { PlaygroundTints } from './playground.types'

/** The size of the drawing of the ground, in its own units; it is stretched to the room it covers. */
export const playgroundGround = { width: 1000, height: 400 } as const

/** How far apart the lines that run to the horizon stand at the near edge of the ground. */
export const playgroundRayGap = 90

/** How many lines run to the horizon on each side of the middle one; the outer ones leave the drawing at its sides. */
export const playgroundRaysPerSide = 24

/** The distance between two lines that run across the ground, as a share of the distance to the near edge. */
export const playgroundDepthStep = 0.25

/** How many lines run across the ground, from the near edge toward the horizon. */
export const playgroundDepths = 36

/**
 * The tints of the playground unless it is given others: the primary color, which is the color of
 * the app, takes all of the tint by day and about two thirds by night, where it reads stronger; the
 * color of a status takes about half, so that it stays pale and the grid shows through.
 */
export const playgroundTints: PlaygroundTints = {
  primary: { light: 1, dark: 0.65 },
  success: { light: 0.5, dark: 0.55 },
  warning: { light: 0.5, dark: 0.55 },
  destructive: { light: 0.45, dark: 0.5 },
}
