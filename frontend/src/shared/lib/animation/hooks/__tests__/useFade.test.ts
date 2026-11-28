import { renderHook } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { useFade } from '../useFade'

describe('useFade', () => {
  it('shows what it is given, and nothing before it has changed once', () => {
    const { result } = renderHook(() => useFade('a'))

    expect(result.current).toEqual({ from: null, to: 'a' })
  })

  it('keeps what it replaced while what shows changes, and tells one thing from another by its key', () => {
    const { result, rerender } = renderHook(({ at }) => useFade(at, (word) => word.at(0)), {
      initialProps: { at: 'one' },
    })

    rerender({ at: 'once' })
    expect(result.current).toEqual({ from: null, to: 'one' })

    rerender({ at: 'two' })
    expect(result.current).toEqual({ from: 'one', to: 'two' })

    rerender({ at: 'twice' })
    expect(result.current).toEqual({ from: 'one', to: 'two' })
  })
})
