import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { advanceTimers, expectNoText, withFakeTimers } from '@/test/steps'

import { Zoom } from '../Zoom'
import { zoomMs } from '../zoom.constants'

describe('Zoom', () => {
  withFakeTimers()

  it('shows the content while it is present, in the state of its way in', () => {
    render(
      <>
        <div id="origin" />
        <Zoom present originId="origin">
          island
        </Zoom>
      </>,
    )

    expect(screen.getByText('island')).toHaveAttribute('data-state', 'open')
  })

  it('renders nothing while it has not been present', () => {
    render(
      <Zoom present={false} originId="origin">
        island
      </Zoom>,
    )

    expectNoText('island')
  })

  it('plays the way back before it removes the content', () => {
    const { rerender } = render(
      <Zoom present originId="origin">
        island
      </Zoom>,
    )

    rerender(
      <Zoom present={false} originId="origin">
        island
      </Zoom>,
    )
    expect(screen.getByText('island')).toHaveAttribute('data-state', 'closed')

    advanceTimers(zoomMs)
    expectNoText('island')
  })

  it('grows out of the element that the id names', () => {
    // The origin sits far to the right and below, and is much smaller than the content.
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (
      this: HTMLElement,
    ) {
      return this.id === 'origin'
        ? DOMRect.fromRect({ x: 410, y: 500, width: 100, height: 28 })
        : DOMRect.fromRect({ x: 0, y: 0, width: 800, height: 600 })
    })

    render(
      <>
        <div id="origin" />
        <Zoom present originId="origin">
          island
        </Zoom>
      </>,
    )

    const island = screen.getByText('island')
    expect(island).toHaveClass('animate-zoom-in')
    expect(island.style.getPropertyValue('--zoom-x')).toBe('60px')
    expect(island.style.getPropertyValue('--zoom-y')).toBe('214px')
    expect(island.style.getPropertyValue('--zoom-scale')).toBe('0.125')
  })

  it('comes and goes without the motion while the element is not there', () => {
    const { rerender } = render(
      <Zoom present originId="not-there">
        island
      </Zoom>,
    )

    expect(screen.getByText('island')).not.toHaveClass('animate-zoom-in')

    rerender(
      <Zoom present={false} originId="not-there">
        island
      </Zoom>,
    )
    expect(screen.getByText('island')).not.toHaveClass('animate-zoom-out')
    advanceTimers(zoomMs)
    expectNoText('island')
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })
})
