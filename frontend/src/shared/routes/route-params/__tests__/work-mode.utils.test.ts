import { describe, expect, it } from 'vitest'

import { workModeOf, workValueOf } from '../work-mode.utils'

describe('workModeOf', () => {
  it('reads the chat from the value of the parameter, and the playground from anything else', () => {
    expect(workModeOf('chat')).toBe('chat')
    expect(workModeOf(null)).toBe('playground')
    expect(workModeOf('')).toBe('playground')
    expect(workModeOf('playground')).toBe('playground')
    expect(workModeOf('other')).toBe('playground')
  })
})

describe('workValueOf', () => {
  it('names the chat in the query, and the playground by no value', () => {
    expect(workModeOf(workValueOf('chat'))).toBe('chat')
    expect(workValueOf('playground')).toBeNull()
  })
})
