import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { useRailFit } from '../hooks/useRailFit'

/** A rail on its fit, which says the share it is drawn at and the length it scrolls past. */
function Rail() {
  const { surfaceRef, scrollerRef, contentRef, scale, maxLength } = useRailFit()
  return (
    <div ref={surfaceRef} data-testid="rail" data-scale={scale} data-max={maxLength ?? 'none'}>
      <div ref={scrollerRef}>
        <div ref={contentRef} data-length="600" />
      </div>
    </div>
  )
}

describe('useRailFit', () => {
  it('fits the length of its content to the height of the window', () => {
    // jsdom lays nothing out: the content says its length, and its boxes add nothing to it.
    vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockImplementation(function (
      this: HTMLElement,
    ) {
      return Number(this.dataset.length ?? 0)
    })
    vi.stubGlobal('innerHeight', 576)

    render(<Rail />)

    // 576 less the 96 the prompt keeps is 480 of room for 600 of rail.
    expect(screen.getByTestId('rail')).toHaveAttribute('data-scale', '0.8')
    expect(screen.getByTestId('rail')).toHaveAttribute('data-max', 'none')
  })
})
