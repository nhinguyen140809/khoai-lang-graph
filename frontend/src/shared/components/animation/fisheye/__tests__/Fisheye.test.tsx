import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { assertPresent } from '@/shared/lib/guards'

import { Fisheye } from '../Fisheye'
import { fisheyeScale } from '../fisheye.utils'

describe('Fisheye', () => {
  it('grows the item under the pointer the most, its neighbours less, and settles them back', () => {
    render(
      <Fisheye className="flex flex-col">
        {[0, 1, 2].map((place) => (
          <button key={place} type="button" data-fisheye-item>
            item
          </button>
        ))}
      </Fisheye>,
    )
    const items = screen.getAllByRole('button')
    const fisheye = assertPresent(items[0]?.parentElement, 'the fisheye that holds the items')
    // The items sit 40px apart, 36px tall; the pointer rests on the middle one.
    const places = new Map(items.map((item, place) => [item, place * 40]))
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (
      this: HTMLElement,
    ) {
      const y = places.get(this)
      return DOMRect.fromRect(y === undefined ? {} : { y, x: 0, width: 36, height: 36 })
    })

    fireEvent.pointerMove(fisheye, { clientY: 58 })

    const expected = [40, 0, 40].map((distance) => fisheyeScale(distance, 96, 0.3))
    items.forEach((item, place) => {
      expect(item.style.getPropertyValue('--fisheye-scale')).toBe(String(expected[place]))
    })

    fireEvent.pointerLeave(fisheye)
    items.forEach((item) => {
      expect(item.style.getPropertyValue('--fisheye-scale')).toBe('1')
    })
  })

  it('grows along the row it is told of, by the place of the pointer across it', () => {
    render(
      <Fisheye axis="horizontal" className="flex flex-row">
        {[0, 1].map((place) => (
          <button key={place} type="button" data-fisheye-item>
            item
          </button>
        ))}
      </Fisheye>,
    )
    const items = screen.getAllByRole('button')
    const fisheye = assertPresent(items[0]?.parentElement, 'the fisheye that holds the items')
    const places = new Map(items.map((item, place) => [item, place * 40]))
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (
      this: HTMLElement,
    ) {
      const x = places.get(this)
      return DOMRect.fromRect(x === undefined ? {} : { x, y: 0, width: 36, height: 36 })
    })

    fireEvent.pointerMove(fisheye, { clientX: 18 })

    const [first, second] = items
    expect(assertPresent(first, 'the first item').style.getPropertyValue('--fisheye-scale')).toBe(
      String(fisheyeScale(0, 96, 0.3)),
    )
    expect(assertPresent(second, 'the second item').style.getPropertyValue('--fisheye-scale')).toBe(
      String(fisheyeScale(40, 96, 0.3)),
    )
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })
})
