'use client'

import { useMachine } from '@xstate/react'
import { useEffect } from 'react'

import type { MouthRoundStep } from '../mouth-steps.reducer'
import { humanMouthMachine, stepOf } from '../mouth-steps.reducer'

/**
 * The mouth of a face through the round of steps it is given (see `humanMouthMachine`): the step it
 * is at and how long it stays, going round again after the last, and starting from the first again
 * when the face is given another round - the round of its mood, or the round of its speaking.
 */
export function useMouthSteps(steps: readonly MouthRoundStep[]): MouthRoundStep {
  const [snapshot, send] = useMachine(humanMouthMachine, { input: { steps } })

  useEffect(() => {
    send({ type: 'STEPS', steps })
  }, [send, steps])

  return stepOf(snapshot.context)
}
