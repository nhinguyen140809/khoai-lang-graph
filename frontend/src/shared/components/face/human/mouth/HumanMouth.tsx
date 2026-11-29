import { type CSSProperties, type ReactNode, useMemo } from 'react'

import { useFade } from '@/shared/lib/animation'
import { renderMarkup } from '@/shared/lib/markup'
import { hashOf } from '@/shared/lib/seed'

import { variantOf } from '../catalog/catalog.utils'
import type { MouthStep } from '../human-face.types'
import { paintTokens } from '../markup/markup.utils'
import { useMouthSteps } from './hooks/useMouthSteps'
import { mouthFamilyOf, mouthLayer, mouthOfStep, mouthShapeOf } from './mouth.utils'
import { humanSpeakingMouths } from './speaking.constants'

/** One drawing of the mouth, as elements painted with the tokens of the face. */
function drawnMouth(variant: string, tokens: Readonly<Record<string, string>>): ReactNode {
  const art = variantOf('mouth', variant)?.art ?? ''
  return renderMarkup(paintTokens(mouthLayer(art), tokens))
}

/** Where the mouth sits: the drawing it shows, and the place aside from its own that it shows it at. */
interface MouthSpot {
  variant: string
  x: number
  y: number
}

/** The style that places a mouth where a step of speaking asks it to sit. */
function placeOf(at: MouthSpot): CSSProperties {
  return { transform: `translate(${String(at.x)}px, ${String(at.y)}px)` }
}

/**
 * One drawing of the mouth, from the art of the mouths: it fades into the next one when the mood
 * asks for another kind of it (see `mouthShapeOf`). While the face speaks, the mouth runs through
 * the mouths of its family that sit near each other in place and size, each step of the round
 * naming the mouth and the place it sits at, a little aside from its own for one that is held
 * (see `humanSpeakingMouths`): the fade of one step into the next closes it where it was and
 * opens it where it lands. `place` is the place that the art gives the mouth in the face.
 */
export function HumanMouth({
  steps,
  rest,
  seed,
  place,
  tokens,
  speaking,
}: {
  steps: readonly MouthStep[]
  rest: string
  seed: string
  place: string | undefined
  tokens: Readonly<Record<string, string>>
  speaking: boolean | undefined
}) {
  // While the face speaks, the round of its family runs in place of the round of its mood.
  const family = mouthFamilyOf(rest)?.key
  const speakingRound =
    speaking === true && family !== undefined ? humanSpeakingMouths[family] : undefined
  const round = speakingRound ?? steps
  const step = useMouthSteps(round)
  const pick = hashOf(`${seed}:mouth-round`)
  const spot = useMemo<MouthSpot>(() => {
    // While the face speaks, the round names the mouth and the place it sits at; otherwise the
    // step names a kind of it, and the mouth stays in its place.
    if ('mouth' in step) {
      return { variant: mouthOfStep(step, rest), x: step.x ?? 0, y: step.y ?? 0 }
    }
    return {
      variant: mouthShapeOf(rest, step.role, pick + (step.role === 'rest' ? 0 : 1)),
      x: 0,
      y: 0,
    }
  }, [rest, step, pick])
  const { from, to } = useFade(spot)
  return (
    <g
      transform={place}
      className={speakingRound === undefined ? undefined : 'human-face-speaking'}
    >
      {from !== null && from !== to && (
        <g className="human-face-mouth-out" style={placeOf(from)}>
          {drawnMouth(from.variant, tokens)}
        </g>
      )}
      <g className="human-face-mouth-in" style={placeOf(to)}>
        {drawnMouth(to.variant, tokens)}
      </g>
    </g>
  )
}
