import { describe, expect, it } from 'vitest'

import { fisheyeScale, nearestPlace } from '../fisheye.utils'

describe('fisheyeScale', () => {
  it('grows the full share under the focus itself', () => {
    expect(fisheyeScale(0, 96, 0.3)).toBe(1.3)
  })

  it('grows nothing at the range, or past it', () => {
    expect(fisheyeScale(96, 96, 0.3)).toBe(1)
    expect(fisheyeScale(200, 96, 0.3)).toBe(1)
    expect(fisheyeScale(40, 0, 0.3)).toBe(1)
  })

  it('falls with the distance on a cosine, so the wave has no corner', () => {
    expect(fisheyeScale(48, 96, 0.3)).toBeCloseTo(1.15, 10)
    expect(fisheyeScale(40, 96, 0.3)).toBeCloseTo(1.18886, 4)
    expect(fisheyeScale(80, 96, 0.3)).toBeCloseTo(1.020096, 4)
  })
})

describe('nearestPlace', () => {
  it('finds the centre nearest to the focus, and none in an empty list', () => {
    expect(nearestPlace([10, 50, 90], 62)).toBe(1)
    expect(nearestPlace([], 62)).toBe(-1)
  })
})
