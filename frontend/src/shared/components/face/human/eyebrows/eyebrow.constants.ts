import type { BrowRole } from '../human-face.types'

/**
 * How the eyebrows hold with the mood, as the strokes of the face's own drawing: raised they
 * lift, drawn together they drop and pull toward the middle of the face (`dy` in the units of
 * the eye part, `sx` about the middle of the face; see the rule `human-face-brows`).
 */
export const humanBrowStates: Readonly<Record<BrowRole, { dy: number; sx: number }>> = {
  rest: { dy: 0, sx: 1 },
  raised: { dy: -13, sx: 1 },
  furrowed: { dy: 5, sx: 0.93 },
}
