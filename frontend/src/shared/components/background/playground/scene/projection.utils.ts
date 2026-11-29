import { playgroundDepthStep } from '../playground.constants'
import { sceneColumnWidth, sceneHorizonRise } from './scene.constants'
import type { SceneCell, ScenePlace } from './scene.types'

/**
 * The place of a cell on the ground, seen in the perspective of the grid of the playground: the
 * farther a row, the smaller an actor on it, the closer its columns, and the higher toward the
 * horizon it stands.
 */
export function placeOf({ column, row }: SceneCell): ScenePlace {
  const scale = 1 / (1 + row * playgroundDepthStep)
  return {
    x: column * sceneColumnWidth * scale,
    y: (scale - 1) * sceneHorizonRise,
    scale,
    order: Math.round(scale * 100),
  }
}
