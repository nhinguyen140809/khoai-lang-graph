import { act } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { createActor } from 'xstate'

import { advanceTimers, withFakeTimers } from '@/test/steps'

import { humanMouthMachine, stepOf } from '../mouth-steps.reducer'

/** The mouth a step asks for, whether its mood names a kind or speaking names a mouth. */
const mouthOf = (step: ReturnType<typeof stepOf>): string =>
  'role' in step ? step.role : step.mouth

const round = [
  { role: 'rest' as const, ms: 1000 },
  { role: 'flat' as const, ms: 500 },
]

function started(steps: readonly (typeof round)[number][] = round) {
  const actor = createActor(humanMouthMachine, { input: { steps } })
  actor.start()
  return actor
}

describe('humanMouthMachine', () => {
  withFakeTimers()

  it('starts the mouth at the first step of its round', () => {
    expect(mouthOf(stepOf(started().getSnapshot().context))).toBe('rest')
  })

  it('goes on to the next step when the time of the step has passed, and comes round again after the last', () => {
    const actor = started()

    advanceTimers(999)
    expect(mouthOf(stepOf(actor.getSnapshot().context))).toBe('rest')

    advanceTimers(1)
    expect(mouthOf(stepOf(actor.getSnapshot().context))).toBe('flat')

    advanceTimers(500)
    expect(mouthOf(stepOf(actor.getSnapshot().context))).toBe('rest')
  })

  it('holds a round of one step, for a mouth with nothing to say', () => {
    const actor = started([{ role: 'rest', ms: 100 } as const])

    advanceTimers(5_000)
    expect(mouthOf(stepOf(actor.getSnapshot().context))).toBe('rest')
  })

  it('starts a new round from its first step when the face is given another, as speaking swaps the round of its mood', () => {
    const actor = started()

    advanceTimers(1000)
    expect(mouthOf(stepOf(actor.getSnapshot().context))).toBe('flat')

    act(() => {
      actor.send({
        type: 'STEPS',
        steps: [{ role: 'open', ms: 300 } as const],
      })
    })

    expect(mouthOf(stepOf(actor.getSnapshot().context))).toBe('open')
  })

  it('draws the first step for a round with none, so that a face never has no mouth', () => {
    const actor = started([])

    expect(mouthOf(stepOf(actor.getSnapshot().context))).toBe('rest')
  })
})
