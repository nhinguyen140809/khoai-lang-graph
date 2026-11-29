import { describe, expect, it } from 'vitest'

import { playgroundGround } from '../playground.constants'
import { crossLinesOf, rayEndsOf } from '../playground-grid.utils'

describe('rayEndsOf', () => {
  it('spreads the lines evenly about the middle of the near edge, past both sides', () => {
    const ends = rayEndsOf()
    const middle = ends[(ends.length - 1) / 2]

    expect(middle).toBe(playgroundGround.width / 2)
    expect(ends.at(0)).toBeLessThan(0)
    expect(ends.at(-1)).toBeGreaterThan(playgroundGround.width)
  })
})

describe('crossLinesOf', () => {
  it('starts at the near edge and crowds toward the horizon', () => {
    const lines = crossLinesOf()
    const gaps = lines.slice(1).map((line, index) => (lines[index] ?? 0) - line)

    expect(lines[0]).toBe(playgroundGround.height)
    expect(lines.every((line) => line > 0)).toBe(true)
    expect(gaps).toEqual(gaps.toSorted((a, b) => b - a))
  })
})
