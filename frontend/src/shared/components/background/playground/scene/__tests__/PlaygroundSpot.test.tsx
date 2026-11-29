import { render } from '@testing-library/react'
import { Activity } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { advanceTimers, withFakeTimers } from '@/test/steps'

import { useWalker } from '../hooks/useWalker'
import { PlaygroundSpot } from '../PlaygroundSpot'
import { sceneArrivalMs, sceneRestMs, sceneStride, sceneWalkMs } from '../scene.constants'
import { useSceneStore } from '../scene.store'
import type { WalkPace } from '../scene.types'

const home = { column: 0, row: 0 }
const area = { columns: [-3, 3], rows: [0, 2] } as const

function Walking({ pace }: { pace: WalkPace }) {
  const spot = useWalker({ id: 'one', home, area, pace })
  return <PlaygroundSpot spot={spot}>actor</PlaygroundSpot>
}

const cellOf = (container: HTMLElement) => {
  const spot = container.querySelector<HTMLElement>('[data-slot="playground-spot"]')
  return `${spot?.dataset.column ?? ''},${spot?.dataset.row ?? ''}`
}

describe('PlaygroundSpot', () => {
  withFakeTimers()

  beforeEach(() => {
    useSceneStore.setState({ spots: {} })
    vi.spyOn(Math, 'random').mockReturnValue(0)
  })

  it('stands at home as it comes, then walks, and walks again after a rest', () => {
    const { container } = render(<Walking pace="wander" />)
    expect(cellOf(container)).toBe('0,0')

    advanceTimers(sceneArrivalMs)
    const first = cellOf(container)
    expect(first).not.toBe('0,0')

    // The rest starts when the walk has ended.
    advanceTimers(sceneStride.columns * sceneWalkMs.column)
    advanceTimers(sceneRestMs.least)
    expect(cellOf(container)).not.toBe(first)
  })

  it('walks on after it was hidden and shows again', () => {
    const shown = (mode: 'visible' | 'hidden') => (
      <Activity mode={mode}>
        <Walking pace="wander" />
      </Activity>
    )
    const { container, rerender } = render(shown('visible'))

    rerender(shown('hidden'))
    advanceTimers(sceneArrivalMs * 2)
    expect(cellOf(container)).toBe('0,0')

    rerender(shown('visible'))
    advanceTimers(sceneArrivalMs)
    expect(cellOf(container)).not.toBe('0,0')
  })

  it('stands where it is while it holds, and goes home when told to', () => {
    const { container, rerender } = render(<Walking pace="wander" />)
    advanceTimers(sceneArrivalMs)
    const reached = cellOf(container)

    rerender(<Walking pace="hold" />)
    advanceTimers(sceneArrivalMs * 2)
    expect(cellOf(container)).toBe(reached)

    rerender(<Walking pace="home" />)
    expect(cellOf(container)).toBe('0,0')
  })

  it('is found where it was when it shows again', () => {
    const first = render(<Walking pace="wander" />)
    advanceTimers(sceneArrivalMs)
    const reached = cellOf(first.container)
    first.unmount()

    const { container } = render(<Walking pace="hold" />)

    expect(cellOf(container)).toBe(reached)
  })

  it('tells what it holds how deep it stands and how long it walks there', () => {
    const { container } = render(
      <PlaygroundSpot spot={{ cell: { column: 0, row: 2 }, walkMs: 700 }}>actor</PlaygroundSpot>,
    )

    const spot = container.querySelector<HTMLElement>('[data-slot="playground-spot"]')
    expect(spot?.style.getPropertyValue('--playground-walk')).toBe('700ms')
    expect(Number(spot?.style.getPropertyValue('--playground-depth'))).toBeLessThan(1)
  })

  it('walks into its area at once when the area changes under it', () => {
    function Bounded({ columns }: { columns: readonly [number, number] }) {
      const spot = useWalker({ id: 'one', home, area: { columns, rows: [0, 0] }, pace: 'wander' })
      return <PlaygroundSpot spot={spot}>actor</PlaygroundSpot>
    }
    const { container, rerender } = render(<Bounded columns={[-3, 3]} />)

    rerender(<Bounded columns={[-3, -1]} />)

    expect(cellOf(container)).toBe('-1,0')
  })
})
