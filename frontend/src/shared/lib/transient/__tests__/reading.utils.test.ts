import { describe, expect, it } from 'vitest'

import { readingMostMs, readingPerWordMs, readingSettleMs } from '../reading.constants'
import { readingMsOf } from '../reading.utils'

describe('readingMsOf', () => {
  it('gives a text with no words the room to come to it', () => {
    expect(readingMsOf('')).toBe(readingSettleMs)
  })

  it('times each word of a text on top of the room to come to it', () => {
    expect(readingMsOf('one two three four five')).toBe(readingSettleMs + 5 * readingPerWordMs)
  })

  it('stays no longer than a while however long a text grows', () => {
    expect(readingMsOf('word '.repeat(1000))).toBe(readingMostMs)
  })
})
