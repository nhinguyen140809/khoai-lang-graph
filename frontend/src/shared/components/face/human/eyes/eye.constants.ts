import type { SoloEyeMotion } from '../human-face.types'

/** How many units of the art an iris moves for a unit of a gaze: the irises move in their lids, which are about a hundred units wide, so a gaze moves them a little. */
export const gazeUnit = 8

/** Where the art of the eyes splits the left eye from the right one, in the units of the eye part: the eyes of a variant lie each on one side of it, so that each eye is drawn from a variant of its own. */
export const eyesMidline = 185

/** Where the middle of each eye lies across, in the units of the eye part, which a motion of an eye of its own turns about. */
export const eyeCenters = { left: 110, right: 295 } as const

/** The height of the middle of an eye in the units of the eye part: an eye drawn upside down turns about it. */
export const eyesMiddleY = 60

/** How long the eyes take to close when a mood changes, in milliseconds: the time of the transition in the style sheet of the face, and a little over. */
export const eyesCloseMs = 130

/** How far an eye looks up or down in its lid, in the units of a gaze (see `gazeUnit`): the iris moves there, and the lid stays. */
export const humanLookOffsets = {
  up: { x: 0, y: -1.4 },
  down: { x: 0, y: 1.3 },
} as const

/** The motions that an eye may have of its own, whatever its family asks of it: a heart swells, a thick set of lashes flutters. */
export const soloEyeMotions = ['pulse', 'flutter'] as const

/** The eyes that have a motion of their own, whatever their family asks of it, and the motion that each has. */
export const humanSoloMotions: Readonly<Record<string, SoloEyeMotion>> = {
  hearts: 'pulse',
  'lashes-up': 'flutter',
}

/**
 * The scale of the movement of the eyes for a variant of them: one whose drawing sits at the edge
 * of the eye (the wing of the winged lashes sweeping wide, the brow of the double lid riding
 * high) or fills it, and one that is nothing but its line, with no pupil to move in its place,
 * moves less than the whole of the gaze, so that the eye stays where the art drew it. The scale
 * multiplies the gaze, the look up or down and the yield of the lid together (see
 * `--human-face-gaze-scale`).
 */
export const humanEyeGazeScales: Readonly<Record<string, number>> = {
  'winged-lashes': 0.5,
  'lashes-up': 0.5,
  'lashes-brow': 0.6,
  'closed-lines': 0.5,
}
