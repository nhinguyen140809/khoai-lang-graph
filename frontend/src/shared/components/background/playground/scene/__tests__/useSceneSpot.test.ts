import { act, renderHook } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { useSceneSpot } from '../hooks/useSceneSpot'
import { useSceneStore } from '../scene.store'

describe('useSceneSpot', () => {
  it('tells where an actor is, from the first time it is placed', () => {
    const { result } = renderHook(() => useSceneSpot('told'))
    expect(result.current).toBeUndefined()

    act(() => {
      useSceneStore.getState().place('told', { cell: { column: 1, row: 2 }, walkMs: 700 })
    })

    expect(result.current?.cell).toEqual({ column: 1, row: 2 })
  })

  it('tells nothing without an id', () => {
    const { result } = renderHook(() => useSceneSpot(undefined))

    expect(result.current).toBeUndefined()
  })
})
