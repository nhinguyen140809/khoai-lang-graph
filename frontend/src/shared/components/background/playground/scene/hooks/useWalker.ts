'use client'

import { useMachine } from '@xstate/react'
import { useEffect } from 'react'

import { usePrefersReducedMotion } from '@/shared/lib/viewport'

import type { SceneSpot, WalkPlan } from '../scene.types'
import { walkMachine } from '../walk.reducer'
import { spotOr } from '../walk.utils'
import { useSceneSpot } from './useSceneSpot'

/**
 * Moves an actor of a scene by its plan (see `walkMachine`) and tells where it is and whether it is
 * on its way. A user who asked for less motion has it go home and stay there.
 */
export function useWalker({ id, home, area, pace }: WalkPlan): SceneSpot & { isWalking: boolean } {
  const isStill = usePrefersReducedMotion()
  const placed = useSceneSpot(id)
  const plan: WalkPlan = { id, home, area, pace: isStill ? 'home' : pace }
  const [snapshot, send] = useMachine(walkMachine, { input: plan })

  // Told after every render; the machine changes only when the plan asks for something else.
  useEffect(() => {
    send({ type: 'PLAN', plan })
  })

  return { ...spotOr(placed, home), isWalking: snapshot.matches('walking') }
}
