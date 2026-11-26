import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { advanceTimers, expectNoText, withFakeTimers } from '@/test/steps'

import { dockZoomMs } from '../dock-zoom.constants'
import { DockZoom } from '../DockZoom'

describe('DockZoom', () => {
  withFakeTimers()

  it('shows the content while it is present, in the state of its way in', () => {
    render(
      <>
        <div id="origin" />
        <DockZoom present originId="origin">
          island
        </DockZoom>
      </>,
    )

    expect(screen.getByText('island')).toHaveAttribute('data-state', 'open')
  })

  it('renders nothing while it has not been present', () => {
    render(
      <DockZoom present={false} originId="origin">
        island
      </DockZoom>,
    )

    expectNoText('island')
  })

  it('plays the way back before it removes the content', () => {
    const { rerender } = render(
      <DockZoom present originId="origin">
        island
      </DockZoom>,
    )

    rerender(
      <DockZoom present={false} originId="origin">
        island
      </DockZoom>,
    )
    expect(screen.getByText('island')).toHaveAttribute('data-state', 'closed')

    advanceTimers(dockZoomMs)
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
        <DockZoom present originId="origin">
          island
        </DockZoom>
      </>,
    )

    const island = screen.getByText('island')
    expect(island).toHaveClass('animate-dock-zoom-in')
    expect(island.style.getPropertyValue('--dock-zoom-x')).toBe('60px')
    expect(island.style.getPropertyValue('--dock-zoom-y')).toBe('214px')
    expect(island.style.getPropertyValue('--dock-zoom-scale')).toBe('0.125')
  })

  it('comes and goes without the motion while the element is not there', () => {
    const { rerender } = render(
      <DockZoom present originId="not-there">
        island
      </DockZoom>,
    )

    expect(screen.getByText('island')).not.toHaveClass('animate-dock-zoom-in')

    rerender(
      <DockZoom present={false} originId="not-there">
        island
      </DockZoom>,
    )
    expect(screen.getByText('island')).not.toHaveClass('animate-dock-zoom-out')
    advanceTimers(dockZoomMs)
    expectNoText('island')
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })
})
