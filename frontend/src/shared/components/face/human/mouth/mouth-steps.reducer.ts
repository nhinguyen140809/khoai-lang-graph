import { assign, setup } from 'xstate'

import type { MouthStep, SpeakingStep } from '../human-face.types'

/** One step of the mouth: the kind that its mood asks of it, or the mouth that speaking names. */
export type MouthRoundStep = MouthStep | SpeakingStep

/** Where the mouth is in its round of steps. */
interface MouthTrack {
  steps: readonly MouthRoundStep[]
  index: number
}

interface HumanMouthEvent {
  type: 'STEPS'
  steps: readonly MouthRoundStep[]
}

const start = (steps: readonly MouthRoundStep[]): MouthTrack => ({ steps, index: 0 })

/** The step after this one. */
function next({ steps, index }: MouthTrack): MouthTrack {
  return { steps, index: (index + 1) % Math.max(steps.length, 1) }
}

/** The step that the mouth is at, with the first step for a round with none. */
export function stepOf({ steps, index }: MouthTrack): MouthRoundStep {
  return steps[index] ?? steps[0] ?? { role: 'rest', ms: 0 }
}

/**
 * The mouth of a face of a person, in its round of steps (see `HumanMouth` for where the round
 * comes from): the mouth is at one step at a time, and goes on to the next when the time of the
 * step has passed, coming round again after the last. A mood that asks for another round starts it
 * from its first step again. The state is the step; what a step draws is the business of the face
 * (see `mouthShapeOf` and `mouthOfStep`).
 */
export const humanMouthMachine = setup({
  types: {
    context: {} as MouthTrack,
    events: {} as HumanMouthEvent,
    input: {} as { steps: readonly MouthRoundStep[] },
  },
  delays: {
    stepMs: ({ context }) => stepOf(context).ms,
  },
  actions: {
    restart: assign(({ event }) => ({ ...start(event.steps) })),
    goNext: assign(({ context }) => next(context)),
  },
}).createMachine({
  id: 'humanMouth',
  initial: 'step',
  context: ({ input }) => start(input.steps),
  on: { STEPS: { target: '.step', reenter: true, actions: 'restart' } },
  states: {
    step: { after: { stepMs: { target: 'step', reenter: true, actions: 'goNext' } } },
  },
})
