import { create } from 'zustand'

import type { SceneSpot } from './scene.types'

interface SceneState {
  /** The spot of each actor, by its id; an actor that never walked has none. */
  spots: Readonly<Record<string, SceneSpot>>
  place: (id: string, spot: SceneSpot) => void
}

/**
 * Where every actor of the scenes of the playground is. What draws an actor reads it here, so that
 * what moves it and what draws it know nothing of each other; a scene that shows again finds its
 * actors where they were.
 */
export const useSceneStore = create<SceneState>()((set) => ({
  spots: {},
  place: (id, spot) => {
    set(({ spots }) => ({ spots: { ...spots, [id]: spot } }))
  },
}))
