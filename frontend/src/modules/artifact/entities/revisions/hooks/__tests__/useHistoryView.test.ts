import { act, renderHook } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { useHistoryView } from '../useHistoryView'

function viewOf(currentVersion: number) {
  return renderHook(({ version }: { version: number }) => useHistoryView(version), {
    initialProps: { version: currentVersion },
  })
}

describe('useHistoryView', () => {
  it('starts closed, with the current version selected and the changes hidden', () => {
    const { result } = viewOf(3)

    expect(result.current.level).toBe('closed')
    expect(result.current.selectedVersion).toBe(3)
    expect(result.current.showsChanges).toBe(false)
  })

  it('opens, steps through the levels, and closes back onto the current version', () => {
    const { result } = viewOf(3)

    act(() => {
      result.current.open()
    })
    expect(result.current.level).toBe('version')

    act(() => {
      result.current.select(2)
    })
    act(() => {
      result.current.setShowsChanges(true)
    })
    act(() => {
      result.current.toggleList()
    })
    expect(result.current.level).toBe('list')

    act(() => {
      result.current.stepBack()
    })
    expect(result.current.level).toBe('version')
    act(() => {
      result.current.stepBack()
    })
    expect(result.current.level).toBe('closed')
    expect(result.current.selectedVersion).toBe(3)
    expect(result.current.showsChanges).toBe(false)
  })

  it('selects a new current version and keeps the level', () => {
    const { result, rerender } = viewOf(2)

    act(() => {
      result.current.open()
    })
    act(() => {
      result.current.select(1)
    })
    rerender({ version: 3 })

    expect(result.current.selectedVersion).toBe(3)
    expect(result.current.level).toBe('version')
  })
})
