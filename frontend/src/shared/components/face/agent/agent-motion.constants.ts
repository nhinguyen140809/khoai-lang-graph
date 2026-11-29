import { cubicBezier, easeInOut } from 'motion/react'

import type { EyeLife, FaceMotions, HeadTurn } from '../face.types'
import type { EyeKind, Pace } from './agent-face.types'

// The classes of the named motions of the face of an agent (see `agent-motion.css`). Every class is written whole,
// so that it is generated. A mood chooses among these in `moodLooks`.

/** The motion of the blobs by the pace of a mood: they drift while a face is at work. */
export const blobMotionClasses = {
  calm: '',
  busy: 'animate-face-blob motion-reduce:animate-none',
} as const satisfies Record<Pace, string>

/** What an eye does by itself: its class, whole so that it is generated, and the token of the time of its motion, to start each face part of the way through it. */
export const eyeLifeLooks = {
  steady: { className: '', durationToken: null },
  breathe: {
    className: 'animate-face-eye-breathe motion-reduce:animate-none',
    durationToken: '--duration-face-eye-breathe',
  },
  squint: {
    className: 'animate-face-eye-squint motion-reduce:animate-none',
    durationToken: '--duration-face-squint',
  },
  wink: {
    className: 'animate-face-eye-wink motion-reduce:animate-none',
    durationToken: '--duration-face-wink',
  },
} as const satisfies Record<EyeLife, { className: string; durationToken: string | null }>

/** The motions that the eyes of the face of an agent can have, by kind, for a page that shows them one at a time. */
export const plainEyeMotions = {
  eyes: ['long', 'round', 'tall', 'flat', 'arc', 'shut', 'cross', 'spiral'],
  eyeLives: ['steady', 'breathe', 'squint', 'wink'],
} as const satisfies {
  eyes: readonly EyeKind[]
  eyeLives: readonly EyeLife[]
}

// How the head turns with the eyes, shared by the gazes that follow them.
const headFollows: HeadTurn = { turn: 3.3, lift: -4.2, roll: 1, bow: 0 }

/**
 * The motions of the face of an agent (see `FaceMotions`): the paths its eyes walk and how each
 * gaze takes them, the loops of its poses and of its body, its blink, its fade and its reach, all
 * of every gaze and of the moves of the body.
 */
export const agentMotions: FaceMotions = {
  // Glances to six places, with a pause at each and a rest between: mostly the eyes look ahead.
  paths: {
    wander: {
      durationMs: 9000,
      stops: [
        [0, 0, 0],
        [0.1, -3, -1.8],
        [0.22, 3, 0.5],
        [0.34, 2.2, 2.6],
        [0.46, -0.7, -2.8],
        [0.58, -3, 1.9],
        [0.7, 1.4, -1.4],
        [0.82, 0, 0],
        [1, 0, 0],
      ],
    },
    // Slowly to the left, back, to the right, back: sideways only, with long pauses.
    glance: {
      durationMs: 8000,
      stops: [
        [0, 0, 0],
        [0.15, -2.5, 0],
        [0.35, -2.5, 0],
        [0.5, 0, 0],
        [0.65, 2.5, 0],
        [0.85, 2.5, 0],
        [1, 0, 0],
      ],
    },
    // Up and to the left, held long, with a glance down and back.
    ponder: {
      durationMs: 9000,
      stops: [
        [0, -3, -2.4],
        [0.55, -3, -2.4],
        [0.63, -0.5, 0.5],
        [0.7, 1.8, 2.4],
        [0.8, 1.8, 2.4],
        [0.9, -3, -2.4],
        [1, -3, -2.4],
      ],
    },
    // The eyes held to one side and a little down, as if on something there, with nothing that moves.
    toward: {
      durationMs: 0,
      stops: [
        [0, 2.6, 0.3],
        [1, 2.6, 0.3],
      ],
    },
    // One round trip of the eyes: to the middle, a nod there (the eyes dip), then on to the right and all the way back.
    scan: {
      durationMs: 3200,
      stops: [
        [0, -3, 0],
        [0.22, 0, 0],
        [0.26, 0, 0],
        [0.31, 0, 2.4],
        [0.37, 0, 0],
        [0.41, 0, 0],
        [0.62, 3, 0],
        [0.68, 3, 0],
        [1, -3, 0],
      ],
    },
  },
  looks: {
    drift: { path: 'wander', gain: 0.4, head: headFollows, rest: { x: 0, y: 0 } },
    glance: { path: 'glance', gain: 1, head: null, rest: { x: 0, y: 0 } },
    ponder: { path: 'ponder', gain: 1, head: headFollows, rest: { x: 0, y: 0 } },
    wander: { path: 'wander', gain: 1, head: headFollows, rest: { x: 0, y: 0 } },
    // The head bows more while the eyes dip.
    scan: {
      path: 'scan',
      gain: 1,
      head: { turn: 1, lift: -1.67, roll: 0, bow: -4 },
      rest: { x: 0, y: 0 },
    },
    // Looking down, the eyes still glance from side to side, a little less than ahead; the face is tipped forward and down and stays so.
    down: {
      path: 'glance',
      gain: 0.7,
      head: { turn: 0, lift: 0, roll: 0, bow: -9 },
      rest: { x: 0, y: 1.6 },
    },
    // The face turns a little to where the eyes look, and keeps there.
    toward: { path: 'toward', gain: 1, head: headFollows, rest: { x: 0, y: 0 } },
    still: { path: null, gain: 0, head: null, rest: { x: 0, y: 0 } },
  },
  // A happy face sways a little; a thinking face tilts to one side and holds, comes back, tilts to the other and holds.
  poseLoops: {
    sway: {
      durationMs: 1700,
      isMirrored: true,
      tracks: { rotate: { values: [-4, 4], ease: easeInOut } },
    },
    tilt: {
      durationMs: 6000,
      tracks: {
        rotate: {
          times: [0, 0.12, 0.38, 0.5, 0.62, 0.88, 1],
          values: [0, 8, 8, 0, -6, -6, 0],
          ease: easeInOut,
        },
      },
    },
  },
  bodyLoops: {
    none: null,
    // A face taken by surprise zooms in slowly, then fast, then slowly again, and out at a steady pace.
    pulse: {
      durationMs: 2600,
      tracks: {
        scale: {
          times: [0, 0.6, 1],
          values: [0.97, 1.22, 0.97],
          ease: [cubicBezier(0.75, 0, 0.25, 1), cubicBezier(0, 0, 1, 1)],
        },
      },
    },
    // A sleeping face breathes: a little larger and smaller.
    breathe: {
      durationMs: 4200,
      isMirrored: true,
      tracks: { scale: { values: [0.96, 1.03], ease: easeInOut } },
    },
    // A face jumps straight up and down, off the ground: it squashes where it lands, stretches as it rises, and falls faster than it rose.
    bounce: {
      durationMs: 800,
      tracks: {
        y: {
          times: [0, 0.5, 1],
          values: [0, -0.42, 0],
          ease: [cubicBezier(0.15, 0.7, 0.4, 1), cubicBezier(0.6, 0, 0.85, 0.3)],
        },
        scaleX: {
          times: [0, 0.5, 1],
          values: [1.14, 0.95, 1.14],
          ease: [cubicBezier(0.15, 0.7, 0.4, 1), cubicBezier(0.6, 0, 0.85, 0.3)],
        },
        scaleY: {
          times: [0, 0.5, 1],
          values: [0.84, 1.1, 0.84],
          ease: [cubicBezier(0.15, 0.7, 0.4, 1), cubicBezier(0.6, 0, 0.85, 0.3)],
        },
      },
    },
    // A waiting face turns right around now and then, a different way each time: the first turn is about its vertical axis, the next about its horizontal axis. Each takes 0.7 seconds of a 20-second round.
    turnaround: {
      durationMs: 20000,
      isPhased: true,
      tracks: {
        rotateY: { times: [0, 0.45, 0.485, 1], values: [0, 0, 360, 360], ease: easeInOut },
        rotateX: { times: [0, 0.95, 0.985, 1], values: [0, 0, 360, 360], ease: easeInOut },
      },
    },
  },
  blink: { ms: 380, everyMs: 3420 },
  fade: { out: 160, in: 800 },
  eyeReach: { x: 1.4, y: 1.15 },
  gazeScale: 1,
  bodyScale: 1,
}
