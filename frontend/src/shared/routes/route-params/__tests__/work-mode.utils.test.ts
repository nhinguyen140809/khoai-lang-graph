import { describe, expect, it } from 'vitest'

import { workModeOf } from '../work-mode.utils'

describe('workModeOf', () => {
  it('reads the playground from the value of the parameter, and the chat from anything else', () => {
    expect(workModeOf('playground')).toBe('playground')
    expect(workModeOf(null)).toBe('chat')
    expect(workModeOf('')).toBe('chat')
    expect(workModeOf('chat')).toBe('chat')
    expect(workModeOf('other')).toBe('chat')
  })
})
