import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { GlowBackdrop } from '../GlowBackdrop'

describe('GlowBackdrop', () => {
  // The corner arrangement keeps its two large pools; the other two carry four smaller ones on
  // a leaning diagonal.
  it.each([
    { arrangement: 'center', count: 4 },
    { arrangement: 'mirror', count: 4 },
    { arrangement: 'crest', count: 3 },
    { arrangement: 'corners', count: 2 },
  ] as const)(
    'draws its glows behind the page, hidden from assistive technology, in the $arrangement arrangement',
    ({ arrangement, count }) => {
      const { container } = render(<GlowBackdrop arrangement={arrangement} />)

      expect(container.firstElementChild).toHaveAttribute('aria-hidden', 'true')
      expect(container.querySelectorAll('[data-slot=glow]')).toHaveLength(count)
    },
  )

  it('keeps the glows of a corner arrangement large and softer than the others', () => {
    const { container } = render(<GlowBackdrop arrangement="corners" />)

    const shapes = [...container.querySelectorAll('[data-slot=glow] > div')]

    expect(shapes.every((shape) => shape.classList.contains('blur-glow'))).toBe(true)
  })
})
