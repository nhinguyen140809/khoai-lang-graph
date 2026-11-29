import { isSameValue } from '@/shared/lib/collections'
import { clamp } from '@/shared/lib/numbers'
import { pickFrom } from '@/shared/lib/seed'

import { sceneRestMs, sceneStride, sceneWalkMs } from './scene.constants'
import type { SceneCell, SceneSpot, WalkArea, WalkPlan } from './scene.types'

/** The cell of the area nearest to a cell. */
export function cellWithin({ column, row }: SceneCell, { columns, rows }: WalkArea): SceneCell {
  return {
    column: clamp(column, { min: columns[0], max: columns[1] }),
    row: clamp(row, { min: rows[0], max: rows[1] }),
  }
}

/** Where an actor is: where it was last placed, else at home, where it has not walked to. */
export function spotOr(placed: SceneSpot | undefined, home: SceneCell): SceneSpot {
  return placed ?? { cell: home, walkMs: 0 }
}

/** The cell a plan wants an actor on without delay: home at the pace `home`, else the nearest cell of its area. */
export function dueCellOf({ home, area, pace }: WalkPlan, cell: SceneCell): SceneCell {
  return pace === 'home' ? home : cellWithin(cell, area)
}

/** The cells of the area that a walk from a cell can end on: those within a stride of it, but itself. */
function reachableFrom(cell: SceneCell, { columns, rows }: WalkArea): SceneCell[] {
  const reachable: SceneCell[] = []
  for (let column = columns[0]; column <= columns[1]; column += 1) {
    for (let row = rows[0]; row <= rows[1]; row += 1) {
      const isNear =
        Math.abs(column - cell.column) <= sceneStride.columns &&
        Math.abs(row - cell.row) <= sceneStride.rows
      if (isNear && !isSameValue(cell, { column, row })) reachable.push({ column, row })
    }
  }
  return reachable
}

/**
 * Where an actor of an area walks next, picked among the cells it can reach by where the numbers
 * from 0 up to 1 fall; one with nowhere to go stays.
 */
export function nextCellOf(cell: SceneCell, area: WalkArea, next: () => number): SceneCell {
  return pickFrom(reachableFrom(cell, area), next) ?? cell
}

/** How long the walk from a cell to another takes, in milliseconds: as long as the longer of its two ways. */
export function walkMsOf(from: SceneCell, to: SceneCell): number {
  return Math.max(
    Math.abs(to.column - from.column) * sceneWalkMs.column,
    Math.abs(to.row - from.row) * sceneWalkMs.row,
  )
}

/** How long an actor stands before it walks again, picked by a number from 0 up to 1. */
export function restMsOf(random: number): number {
  return sceneRestMs.least + random * (sceneRestMs.most - sceneRestMs.least)
}
