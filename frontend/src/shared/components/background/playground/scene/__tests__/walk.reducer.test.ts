import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createActor, SimulatedClock } from 'xstate'

import { sceneArrivalMs, sceneRestMs, sceneStride, sceneWalkMs } from '../scene.constants'
import { useSceneStore } from '../scene.store'
import type { WalkPlan } from '../scene.types'
import { walkMachine } from '../walk.reducer'

const plan: WalkPlan = {
  id: 'one',
  home: { column: 0, row: 0 },
  area: { columns: [-3, 3], rows: [0, 0] },
  pace: 'wander',
}

/** The longest that one walk along the near row takes. */
const strideMs = sceneStride.columns * sceneWalkMs.column

function started(first: Partial<WalkPlan> = {}) {
  const clock = new SimulatedClock()
  const actor = createActor(walkMachine, { input: { ...plan, ...first }, clock }).start()
  const tell = (next: Partial<WalkPlan> = {}) => {
    actor.send({ type: 'PLAN', plan: { ...plan, ...first, ...next } })
  }
  const cell = () => useSceneStore.getState().spots[plan.id]?.cell
  const isIn = (state: 'arriving' | 'resting' | 'walking' | 'standing') =>
    actor.getSnapshot().matches(state)
  tell()
  return { actor, clock, tell, cell, isIn }
}

describe('walkMachine', () => {
  beforeEach(() => {
    useSceneStore.setState({ spots: {} })
    // The first cell within reach, and the shortest rest.
    vi.spyOn(Math, 'random').mockReturnValue(0)
  })

  it('stands as it comes, then walks, and rests once it has arrived before it walks again', () => {
    const { clock, cell, isIn } = started()
    expect(isIn('arriving')).toBe(true)

    clock.increment(sceneArrivalMs)
    expect(isIn('walking')).toBe(true)
    const first = cell()

    clock.increment(strideMs)
    expect(isIn('resting')).toBe(true)

    clock.increment(sceneRestMs.least - 1)
    expect(cell()).toEqual(first)
    clock.increment(1)
    expect(isIn('walking')).toBe(true)
    expect(cell()).not.toEqual(first)
  })

  it('ends the walk it is on when told to hold, and stands after it', () => {
    const { clock, tell, cell, isIn } = started()
    clock.increment(sceneArrivalMs)
    const reached = cell()

    tell({ pace: 'hold' })
    expect(isIn('walking')).toBe(true)

    clock.increment(strideMs)
    expect(isIn('standing')).toBe(true)
    clock.increment(sceneArrivalMs * 2)
    expect(cell()).toEqual(reached)
  })

  it('turns home at once when told to, and stays there', () => {
    const { clock, tell, cell, isIn } = started()
    clock.increment(sceneArrivalMs)

    tell({ pace: 'home' })
    expect(cell()).toEqual(plan.home)
    expect(isIn('walking')).toBe(true)

    clock.increment(strideMs)
    expect(isIn('standing')).toBe(true)
  })

  it('walks into its area at once when the area changes under it', () => {
    const { tell, cell, isIn } = started()

    tell({ area: { columns: [-3, -1], rows: [0, 0] } })

    expect(cell()).toEqual({ column: -1, row: 0 })
    expect(isIn('walking')).toBe(true)
  })

  it.each([0, sceneArrivalMs])(
    'does not change when it is told the same plan with new objects, after %s ms',
    (ms) => {
      const { actor, clock, tell } = started()
      clock.increment(ms)
      const before = actor.getSnapshot()

      tell({ home: { ...plan.home }, area: { ...plan.area } })

      expect(actor.getSnapshot()).toBe(before)
    },
  )

  it('keeps the time of its rest when it is told the same plan again', () => {
    const { clock, tell, isIn } = started()
    clock.increment(sceneArrivalMs - 1)

    tell()
    clock.increment(1)

    expect(isIn('walking')).toBe(true)
  })

  it('stays where the area leaves it nowhere to go', () => {
    const { clock, cell, isIn } = started({ area: { columns: [0, 0], rows: [0, 0] } })

    clock.increment(sceneArrivalMs)

    expect(cell()).toBeUndefined()
    expect(isIn('arriving')).toBe(true)
  })

  it('comes anew when the plan is of another actor', () => {
    const { clock, tell, isIn } = started()
    clock.increment(sceneArrivalMs)

    tell({ id: 'other' })

    expect(isIn('arriving')).toBe(true)
  })
})
