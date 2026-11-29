'use client'

import { useSceneStore } from '../scene.store'
import type { SceneSpot } from '../scene.types'

/** Where an actor of a scene is; none before it is first placed, or without an id. */
export function useSceneSpot(id: string | undefined): SceneSpot | undefined {
  return useSceneStore((state) => (id === undefined ? undefined : state.spots[id]))
}
