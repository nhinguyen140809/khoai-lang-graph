import { describe, expect, it } from 'vitest'

import { workAddressOf } from '../work-area.utils'

describe('workAddressOf', () => {
  it('sets the parameter for the playground on the address of the page', () => {
    expect(workAddressOf('/projects/p1', new URLSearchParams(), 'playground')).toBe(
      '/projects/p1?work=playground',
    )
  })

  it('keeps the other parameters of the page in the address of either mode', () => {
    const params = new URLSearchParams('reader=documents&item=i1')
    expect(workAddressOf('/projects/p1', params, 'playground')).toBe(
      '/projects/p1?reader=documents&item=i1&work=playground',
    )
  })

  it('leaves the parameter out for the chat, and takes it away from the playground', () => {
    const params = new URLSearchParams('reader=documents&work=playground')
    expect(workAddressOf('/projects/p1', params, 'chat')).toBe('/projects/p1?reader=documents')
  })
})
