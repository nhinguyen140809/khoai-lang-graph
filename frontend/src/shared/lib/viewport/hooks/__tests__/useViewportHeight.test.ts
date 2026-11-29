import { act, renderHook } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { useViewportHeight } from '../useViewportHeight'

describe('useViewportHeight', () => {
  it('gives the height of the window, and follows it as the window resizes', () => {
    vi.stubGlobal('innerHeight', 700)
    const { result } = renderHook(() => useViewportHeight())
    expect(result.current).toBe(700)

    vi.stubGlobal('innerHeight', 420)
    act(() => {
      window.dispatchEvent(new Event('resize'))
    })

    expect(result.current).toBe(420)
  })
})
