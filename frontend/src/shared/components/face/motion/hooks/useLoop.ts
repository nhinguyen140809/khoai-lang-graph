'use client'

import { useMotionValue, useTransform } from 'motion/react'

import { type Loop, type LoopValues, useClock, useLoopValues } from '@/shared/lib/animation'
import { usePrefersReducedMotion } from '@/shared/lib/viewport'

import type { FaceMotions, GazeTiming } from '../../face.types'
import { useFade } from './useFade'

/** When a loop moves: where along its round it starts, whether its mood is changing, whether it runs at all (not when the face is out of sight). */
type LoopTiming = Omit<GazeTiming, 'reachScale'>

/**
 * Where a repeating motion of the whole face has each of its tracks over time. A loop that goes
 * back the way it came runs its round forward and back; the others start again. A phased loop starts
 * each face at a point of its own, so that faces side by side do not move together. The loop is
 * taken in full once the mood has changed, and not at all while it changes or for a user who asked
 * for less motion. Out of sight (`isRunning` false) the loop is held where it is. The fade times
 * are those of the kind of face (see `FaceMotions`).
 */
export function useLoop(
  loop: Loop | null,
  { phase, isChanging, isRunning }: LoopTiming,
  fade: FaceMotions['fade'],
): LoopValues {
  const isStill = usePrefersReducedMotion()
  const isTaken = loop !== null && !isStill
  const clock = useMotionValue(0)
  const gain = useFade(isTaken ? 1 : 0, isChanging, fade)

  useClock(
    clock,
    {
      durationMs: loop === null || isStill ? null : loop.durationMs,
      start: loop?.isPhased === true ? phase : 0,
      isMirrored: loop?.isMirrored === true,
    },
    isRunning,
  )

  const position = useTransform(clock, (value) => (loop?.isMirrored === true ? value : value % 1))
  return useLoopValues(position, loop?.tracks ?? {}, gain)
}
