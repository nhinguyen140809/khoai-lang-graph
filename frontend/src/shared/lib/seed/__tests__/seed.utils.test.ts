import { describe, expect, it } from 'vitest'

import { hashOf, pickFrom, randomOf, stirred, streamOf } from '../seed.utils'

describe('hashOf', () => {
  it('is the same for the same text, and another for another', () => {
    expect(hashOf('analyst')).toBe(hashOf('analyst'))
    expect(hashOf('analyst')).not.toBe(hashOf('validator'))
  })
})

describe('stirred', () => {
  it('scatters seeds that lie in a pattern between them', () => {
    expect(stirred(1000)).not.toBe(stirred(2000))
    expect(stirred(1000)).toBe(stirred(1000))
  })
})

describe('streamOf', () => {
  it('gives the numbers of its seed, the same each time and one after another', () => {
    const first = streamOf(42)
    const second = streamOf(42)

    expect(first()).toBe(second())
    expect(first()).toBeGreaterThan(0)
    expect(first()).toBeLessThan(1)
  })

  it('gives another run of numbers for another seed', () => {
    expect(streamOf(42)()).not.toBe(streamOf(43)())
  })
})

describe('randomOf', () => {
  it('gives the numbers of its text, the same each time', () => {
    expect(randomOf('ada')()).toBe(randomOf('ada')())
    expect(randomOf('ada')()).not.toBe(randomOf('bob')())
  })
})

describe('pickFrom', () => {
  it('takes one of a list by where the numbers fall, and none from an empty one', () => {
    const next = streamOf(42)

    const letters = ['a', 'b', 'c'] as const
    const empty: readonly string[] = []
    const item = pickFrom(letters, next)
    const none = pickFrom(empty, next)
    expect(['a', 'b', 'c']).toContain(item)
    expect(none).toBeUndefined()
  })
})
