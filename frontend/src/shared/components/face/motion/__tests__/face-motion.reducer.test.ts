import { describe, expect, it } from 'vitest'
import { createActor, SimulatedClock } from 'xstate'

// The blink of the face of an agent, as the numbers of the kind of face that the test drives.
const blink = { ms: 380, everyMs: 3420 }
import { faceMotionMachine, type FaceMotionValue, type MotionTarget } from '../face-motion.reducer'

const still: MotionTarget = {
  pose: 'none',
  body: 'none',
  lives: ['steady', 'steady'],
  canBlink: true,
}

function started(look: MotionTarget, phase = 0) {
  const clock = new SimulatedClock()
  const actor = createActor(faceMotionMachine, { input: { look, phase, blink }, clock }).start()
  const value = (): FaceMotionValue => actor.getSnapshot().value
  return { actor, clock, value }
}

describe('faceMotionMachine', () => {
  it('starts each motion in the state that the look asks for', () => {
    const { value } = started({
      pose: 'tilt',
      body: 'pulse',
      lives: ['breathe', 'squint'],
      canBlink: true,
    })

    expect(value()).toMatchObject({
      pose: 'tilt',
      body: 'pulse',
      leftEye: 'breathe',
      rightEye: 'squint',
    })
  })

  it('moves each motion to the state of a new look', () => {
    const { actor, value } = started(still)

    actor.send({
      type: 'LOOK',
      look: { pose: 'sway', body: 'breathe', lives: ['steady', 'squint'], canBlink: true },
    })

    expect(value()).toMatchObject({
      pose: 'sway',
      body: 'breathe',
      leftEye: 'steady',
      rightEye: 'squint',
    })
  })

  it('blinks after its wait and opens its eyes again after the time of a blink', () => {
    const { clock, value } = started(still)

    expect(value().blink).toBe('waiting')
    clock.increment(0)
    expect(value().blink).toBe('blinking')
    clock.increment(blink.ms)
    expect(value().blink).toBe('waiting')
    clock.increment(blink.everyMs - 1)
    expect(value().blink).toBe('waiting')
    clock.increment(1)
    expect(value().blink).toBe('blinking')
  })

  it('starts the first blink of a face part of the way through the wait, by its phase', () => {
    const { clock, value } = started(still, 0.5)

    clock.increment(blink.everyMs * 0.5 - 1)
    expect(value().blink).toBe('waiting')
    clock.increment(1)
    expect(value().blink).toBe('blinking')
  })

  it('does not blink with eyes that cannot, and goes on waiting', () => {
    const { clock, value } = started({ ...still, canBlink: false })

    clock.increment(blink.everyMs * 3)
    expect(value().blink).toBe('waiting')
  })

  it('blinks no more while held, and waits again from the start once released', () => {
    const { actor, clock, value } = started(still, 1)

    actor.send({ type: 'HOLD' })
    clock.increment(blink.everyMs * 2)
    expect(value().blink).toBe('held')

    actor.send({ type: 'RELEASE' })
    expect(value().blink).toBe('waiting')
    clock.increment(blink.everyMs)
    expect(value().blink).toBe('blinking')
  })
})
