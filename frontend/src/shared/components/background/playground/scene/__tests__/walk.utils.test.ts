import { describe, expect, it } from 'vitest'

import { placeOf } from '../projection.utils'
import { sceneColumnWidth, sceneRestMs, sceneStride, sceneWalkMs } from '../scene.constants'
import type { WalkArea } from '../scene.types'
import { cellWithin, dueCellOf, nextCellOf, restMsOf, spotOr, walkMsOf } from '../walk.utils'

const area: WalkArea = { columns: [-3, 3], rows: [0, 2] }
const home = { column: 0, row: 0 }

describe('placeOf', () => {
  it('puts the near row at full size on the foot of the scene', () => {
    expect(placeOf({ column: 1, row: 0 })).toMatchObject({ x: sceneColumnWidth, y: 0, scale: 1 })
  })

  it('draws a farther row smaller, closer to the middle, higher and behind', () => {
    const near = placeOf({ column: 2, row: 0 })
    const far = placeOf({ column: 2, row: 2 })

    expect(far.scale).toBeLessThan(near.scale)
    expect(far.x).toBeLessThan(near.x)
    expect(far.y).toBeLessThan(near.y)
    expect(far.order).toBeLessThan(near.order)
  })
})

describe('nextCellOf', () => {
  it.each([0, 0.25, 0.5, 0.75, 0.999])(
    'walks within a stride and the area, picked by %s',
    (random) => {
      const next = nextCellOf(home, area, () => random)

      expect(next).not.toEqual(home)
      expect(Math.abs(next.column)).toBeLessThanOrEqual(sceneStride.columns)
      expect(next.row).toBeLessThanOrEqual(sceneStride.rows)
      expect(next.row).toBeGreaterThanOrEqual(0)
    },
  )

  it('stays where there is nowhere else to go', () => {
    expect(nextCellOf(home, { columns: [0, 0], rows: [0, 0] }, () => 0.5)).toEqual(home)
  })
})

describe('cellWithin', () => {
  it('gives the nearest cell of the area', () => {
    expect(cellWithin({ column: -9, row: 9 }, area)).toEqual({ column: -3, row: 2 })
  })
})

describe('spotOr', () => {
  it('is where the actor was placed, else its home with no walk', () => {
    const placed = { cell: { column: 1, row: 1 }, walkMs: 900 }

    expect(spotOr(placed, home)).toBe(placed)
    expect(spotOr(undefined, home)).toEqual({ cell: home, walkMs: 0 })
  })
})

describe('dueCellOf', () => {
  const out = { column: 9, row: 0 }

  it('is home at the pace home, else the nearest cell of the area', () => {
    expect(dueCellOf({ id: 'one', home, area, pace: 'home' }, out)).toEqual(home)
    expect(dueCellOf({ id: 'one', home, area, pace: 'hold' }, out)).toEqual({ column: 3, row: 0 })
  })
})

describe('walkMsOf', () => {
  it('takes as long as the longer way of the walk', () => {
    expect(walkMsOf(home, { column: 2, row: 1 })).toBe(2 * sceneWalkMs.column)
    expect(walkMsOf(home, home)).toBe(0)
  })
})

describe('restMsOf', () => {
  it('rests from the shortest to the longest rest', () => {
    expect(restMsOf(0)).toBe(sceneRestMs.least)
    expect(restMsOf(1)).toBe(sceneRestMs.most)
  })
})
