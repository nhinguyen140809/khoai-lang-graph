'use client'

import { type RefObject, useRef } from 'react'

import { useIsInView } from '@/shared/lib/viewport'

import type {
  EyesMotion,
  FaceDrive,
  FaceMotionTiming,
  GazeTiming,
  GazeValues,
  MotionLook,
} from '../../face.types'
import { useFaceMotionStates } from './useFaceMotionStates'
import { useFaceStyles } from './useFaceStyles'
import { useGaze } from './useGaze'

/**
 * Every motion of a face that does not depend on what the face is drawn of: where it looks over
 * time, what it does as a whole (its pose and its body, with the turns that follow the gaze), and
 * the timing of the blink. It is given the look of the state that the face shows, what its eyes
 * do by themselves, when it moves (see `GazeTiming`; `isRunning` is not given, since the face out
 * of sight is found here, from the `ref` that this returns for the face to hold) or is told to
 * stand still, and the motions of its kind of face (see `FaceMotions`), which hold the paths, the
 * loops and the numbers. A way of drawing a face takes these and draws them.
 */
export function useFaceMotion(
  moodLook: MotionLook,
  eyes: EyesMotion,
  { phase, isChanging, reachScale, motions, isStill }: FaceMotionTiming,
  drive?: FaceDrive,
) {
  const ref: RefObject<HTMLSpanElement | null> = useRef<HTMLSpanElement>(null)
  const isInView = useIsInView(ref)
  const timing: GazeTiming = {
    phase,
    isChanging,
    isRunning: isInView && !isStill,
    reachScale,
  }
  const gaze: GazeValues = useGaze(motions.looks[moodLook.gaze], timing, drive?.look, motions)
  // A still face asks for the eyes that do nothing: they cannot blink, so none slips in before
  // the hold arrives, and their lives are steady.
  const stillEyes: EyesMotion = { lives: ['steady', 'steady'], canBlink: false }
  const motionStates = useFaceMotionStates(moodLook, isStill === true ? stillEyes : eyes, {
    isHeld: isChanging || !isInView || isStill === true,
    phase,
    blink: motions.blink,
  })
  const { poseStyle, headStyle, bodyStyle } = useFaceStyles(
    motionStates,
    gaze.head,
    { ...timing, motions },
    drive?.move,
  )
  return { ref, isInView, gaze, motions: motionStates, poseStyle, headStyle, bodyStyle }
}
