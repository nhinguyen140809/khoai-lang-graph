import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { GlowBackground } from '../GlowBackground'

describe('GlowBackground', () => {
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
      const { container } = render(<GlowBackground arrangement={arrangement} />)

      expect(container.firstElementChild).toHaveAttribute('aria-hidden', 'true')
      expect(container.querySelectorAll('[data-slot=glow]')).toHaveLength(count)
    },
  )

  it('keeps the glows of a corner arrangement large and softer than the others', () => {
    const { container } = render(<GlowBackground arrangement="corners" />)

    const shapes = [...container.querySelectorAll('[data-slot=glow] > div')]

    expect(shapes.every((shape) => shape.classList.contains('blur-glow'))).toBe(true)
  })

  it('gives its classes to the glows and to the grain', () => {
    const { container } = render(<GlowBackground className="h-160" />)

    expect(container.querySelectorAll('.h-160')).toHaveLength(2)
  })
})
