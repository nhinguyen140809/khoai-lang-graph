import { assign, setup } from 'xstate'

import { isSameValue } from '@/shared/lib/collections'

import { sceneArrivalMs } from './scene.constants'
import { useSceneStore } from './scene.store'
import type { SceneCell, WalkPlan } from './scene.types'
import { dueCellOf, nextCellOf, restMsOf, spotOr, walkMsOf } from './walk.utils'

interface WalkEvent {
  /** What the actor is to do, told again whenever it may have changed. */
  type: 'PLAN'
  plan: WalkPlan
}

/** Where the actor of a plan is, as the scenes hold it. */
function spotOf({ id, home }: WalkPlan) {
  return spotOr(useSceneStore.getState().spots[id], home)
}

/** Whether the actor of a plan stands elsewhere than the plan wants it. */
function isAstray(plan: WalkPlan): boolean {
  const { cell } = spotOf(plan)
  return !isSameValue(cell, dueCellOf(plan, cell))
}

/** Places the actor of a plan on the cell it walks to, with the time that the walk takes. */
function walkTo(plan: WalkPlan, cell: SceneCell) {
  const from = spotOf(plan).cell
  useSceneStore.getState().place(plan.id, { cell, walkMs: walkMsOf(from, cell) })
}

/**
 * How one actor walks a scene by its plan. Where it is lives in the store of the scenes, which the
 * machine places it in; the machine holds the plan, and the time of what the actor does.
 *
 * - `placed`: it has been drawn where it is, and waits to be told its plan.
 * - `deciding`: it walks at once to where the plan wants it if it is elsewhere; else it stands for
 *   the paces `hold` and `home`, and wanders for the pace `wander`.
 * - `arriving` and `resting`: it stands a while, longer when it has never walked, then walks to a
 *   cell nearby.
 * - `walking`: it is on its way for as long as the walk takes, then decides again. A new plan turns
 *   it at once only when it wants the actor elsewhere; else it is followed after the walk.
 * - `standing`: it stays until the plan is another.
 */
export const walkMachine = setup({
  types: {
    context: {} as WalkPlan,
    events: {} as WalkEvent,
    input: {} as WalkPlan,
  },
  delays: {
    arrival: sceneArrivalMs,
    rest: () => restMsOf(Math.random()),
    walk: ({ context }) => spotOf(context).walkMs,
  },
  guards: {
    isNewPlan: ({ context, event }) => !isSameValue(context, event.plan),
    isCalledAway: ({ context, event }) => context.id !== event.plan.id || isAstray(event.plan),
    isAstray: ({ context }) => isAstray(context),
    isToStand: ({ context }) => context.pace !== 'wander',
    isNewcomer: ({ context }) => spotOf(context).walkMs === 0,
    hasRoom: ({ context }) => {
      const { cell } = spotOf(context)
      return !isSameValue(cell, nextCellOf(cell, context.area, Math.random))
    },
  },
  actions: {
    takePlan: assign(({ event }) => event.plan),
    walkToDue: ({ context }) => {
      walkTo(context, dueCellOf(context, spotOf(context).cell))
    },
    wander: ({ context }) => {
      walkTo(context, nextCellOf(spotOf(context).cell, context.area, Math.random))
    },
  },
}).createMachine({
  id: 'walk',
  initial: 'placed',
  context: ({ input }) => input,
  on: { PLAN: { guard: 'isNewPlan', target: '.deciding', actions: 'takePlan' } },
  states: {
    placed: { on: { PLAN: { target: 'deciding', actions: 'takePlan' } } },
    deciding: {
      always: [
        { guard: 'isAstray', target: 'walking', actions: 'walkToDue' },
        { guard: 'isToStand', target: 'standing' },
        { guard: 'isNewcomer', target: 'arriving' },
        { target: 'resting' },
      ],
    },
    arriving: { after: { arrival: { guard: 'hasRoom', target: 'walking', actions: 'wander' } } },
    resting: { after: { rest: { guard: 'hasRoom', target: 'walking', actions: 'wander' } } },
    walking: {
      after: { walk: 'deciding' },
      on: {
        PLAN: [
          { guard: 'isCalledAway', target: 'deciding', actions: 'takePlan' },
          { guard: 'isNewPlan', actions: 'takePlan' },
        ],
      },
    },
    standing: {},
  },
})
