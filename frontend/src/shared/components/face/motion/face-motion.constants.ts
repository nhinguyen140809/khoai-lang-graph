import type { Body, Gaze, Pose } from '../face.types'

// The names of the motions that every face shares, whatever it is drawn of and whatever kind of
// face it is; the numbers, the paths and the loops behind them are each kind of face its own (see
// `FaceMotions`, `agentMotions` and `humanMotions`). This file holds the names only, for pages
// that show the motions one at a time.

/** Every motion of the whole of a face, by kind, for a page that shows them one at a time. A body that is `none` moves nothing. */
export const faceMotionKinds = {
  poses: ['sway', 'tilt'],
  bodies: ['pulse', 'breathe', 'bounce', 'turnaround'],
  gazes: ['wander', 'drift', 'ponder', 'glance', 'scan', 'down', 'toward', 'still'],
} as const satisfies {
  poses: readonly Pose[]
  bodies: readonly Exclude<Body, 'none'>[]
  gazes: readonly Gaze[]
}
