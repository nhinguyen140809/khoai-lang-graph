'use client'

import { cn } from 'cn'
import { motion, type MotionStyle } from 'motion/react'
import { useCallback, useEffect, useMemo } from 'react'

import { hashOf } from '@/shared/lib/seed'

import { faceSizeClasses } from '../face.constants'
import type { EyesMotion } from '../face.types'
import { useFaceState } from '../hooks/useFaceState'
import { tokensOf, variantOf } from './catalog/catalog.utils'
import { eyebrowsOf } from './eyebrows/eyebrow.utils'
import { HumanEyebrows } from './eyebrows/HumanEyebrows'
import { eyesCloseMs, gazeUnit, humanSoloMotions } from './eyes/eye.constants'
import { eyesOf } from './eyes/eye.utils'
import { useHumanEyes } from './eyes/hooks/useHumanEyes'
import { HumanEyes } from './eyes/HumanEyes'
import { useHumanFaceArt } from './hooks/useHumanFaceArt'
import type { HumanFaceProps, HumanMoodLook } from './human-face.types'
import { humanLooks } from './human-looks.constants'
import { humanMotions } from './human-motion.constants'
import { HumanMouth } from './mouth/HumanMouth'
import { mouthOf } from './mouth/mouth.utils'

/** What the look of a mood asks of the eyes of the face of a person: nothing of their own, and a blink unless they are shut. */
export function eyesMotionOf(look: HumanMoodLook): EyesMotion {
  return { lives: ['steady', 'steady'], canBlink: look.isEyesShut !== true }
}

/** Where along its rounds the face of a seed starts, from 0 up to 1, so that two faces side by side do not move together. */
export function phaseOf(hash: number): number {
  return (hash % 1000) / 1000
}

/**
 * The face of a person, drawn beside the face of an agent with the same props. The picture comes
 * from the catalog of the faces (a part that the spec does not name comes from the seed); what
 * moves it is what every face has (see `useFaceState`), with less of the gaze than a face of an
 * agent takes: the body breathes, the head sways and tilts and turns with the eyes,
 * and the eyes look about, blink, and close while a mood changes the eyes and the mouth. Like the
 * face of an agent, it is hidden from assistive technology, since the name sits beside it.
 */
export function HumanFace({
  seed,
  spec,
  frame = 'circle',
  mood = 'idle',
  drive,
  size = 'default',
  speaking,
  isStill = false,
  isFlipped,
  className,
}: HumanFaceProps) {
  const {
    ref,
    isInView,
    isRested,
    isChanging,
    settle,
    look,
    gaze,
    motions,
    poseStyle,
    headStyle,
    bodyStyle,
  } = useFaceState({
    looks: humanLooks,
    mood,
    drive,
    eyesOf: eyesMotionOf,
    phase: phaseOf(hashOf(seed)),
    motions: humanMotions,
    isStill,
  })
  // The eyes have closed after the time that they take to: a change of mood is shown then.
  useEffect(() => {
    if (!isChanging) return
    const timer = setTimeout(settle, eyesCloseMs)
    return () => {
      clearTimeout(timer)
    }
  }, [isChanging, settle])
  const rest = eyesOf(seed, spec)
  const eyes = useHumanEyes(look.eyes, rest, seed)
  const tokens = useMemo(() => tokensOf(spec, seed), [spec, seed])
  const soloMotion = humanSoloMotions[rest]
  const { left, right } = eyes
  const renderEyes = useCallback(
    (place: string | undefined) => (
      <HumanEyes left={left} right={right} place={place} tokens={tokens} motion={soloMotion} />
    ),
    [left, right, tokens, soloMotion],
  )
  const restMouth = mouthOf(seed, spec)
  const renderMouth = useCallback(
    (place: string | undefined) => (
      <HumanMouth
        steps={look.mouth}
        rest={restMouth}
        seed={seed}
        place={place}
        tokens={tokens}
        speaking={speaking}
      />
    ),
    [look.mouth, restMouth, seed, tokens, speaking],
  )
  const restBrows = variantOf('eyebrows', eyebrowsOf(seed, spec))?.art ?? ''
  const renderEyebrows = useCallback(
    (place: string | undefined) => (
      <HumanEyebrows role={look.eyebrows ?? 'rest'} art={restBrows} place={place} tokens={tokens} />
    ),
    [look.eyebrows, restBrows, tokens],
  )
  const { picture, background } = useHumanFaceArt(seed, spec, {
    eyes: renderEyes,
    mouth: renderMouth,
    eyebrows: renderEyebrows,
  })

  return (
    <span
      ref={ref}
      aria-hidden
      data-frame={frame}
      style={{ backgroundColor: frame === 'none' ? undefined : background }}
      data-slot="human-face"
      data-mood={mood}
      data-resting={isRested || undefined}
      className={cn(
        'relative inline-flex shrink-0',
        frame === 'circle' && 'overflow-hidden rounded-full',
        (!isInView || isStill) && 'face-paused',
        isFlipped && '-scale-x-100',
        faceSizeClasses[size],
        className,
      )}
    >
      <motion.span data-slot="human-face-body" className="absolute inset-0" style={bodyStyle}>
        <motion.span data-slot="human-face-pose" className="absolute inset-0" style={poseStyle}>
          <motion.span data-slot="human-face-head" className="absolute inset-0" style={headStyle}>
            <motion.span
              data-slot="human-face-picture"
              data-covered={isChanging || undefined}
              data-blinking={motions.isBlinking || undefined}
              className="absolute inset-0"
              style={
                {
                  '--human-face-eye-x': gaze.eye.x,
                  '--human-face-eye-y': gaze.eye.y,
                  '--human-face-unit': `${String(gazeUnit)}px`,
                } as MotionStyle
              }
            >
              {picture}
            </motion.span>
          </motion.span>
        </motion.span>
      </motion.span>
    </span>
  )
}
