import { describe, expect, it, vi } from 'vitest'

import { assertPresent } from '@/shared/lib/guards'
import { renderWithProviders } from '@/test/render'
import { press } from '@/test/steps'

import { FloatingStack, FloatingSurface } from '../floating-surface'
import { surfaceCases } from './floating-surface.data'

// The rendered surface, the only thing the card under test holds.
function surfaceOf(container: HTMLElement) {
  return assertPresent(
    container.querySelector('[data-slot="floating-surface"]'),
    'The floating surface rendered.',
  )
}

describe('FloatingSurface', () => {
  it.each(surfaceCases)('floats $name', ({ props, classes }) => {
    const { container } = renderWithProviders(<FloatingSurface {...props} />)

    for (const className of classes) {
      expect(surfaceOf(container)).toHaveClass(className)
    }
  })

  it('takes the classes it is given over its own', () => {
    const { container } = renderWithProviders(<FloatingSurface className="z-50 p-6" />)

    expect(surfaceOf(container)).toHaveClass('z-50', 'p-6')
    expect(surfaceOf(container)).not.toHaveClass('z-20', 'p-3')
  })

  it('flows in its parent, with nothing of a place, when it is inline', () => {
    const { container } = renderWithProviders(<FloatingSurface placement="inline" />)

    expect(surfaceOf(container)).toHaveClass('shadow-lg')
    expect(surfaceOf(container)).not.toHaveClass('absolute', 'z-20', 'bottom-4', 'right-4')
  })

  it('answers a click and renders as the element it is asked for', async () => {
    const onClick = vi.fn()
    const { container } = renderWithProviders(<FloatingSurface as="section" onClick={onClick} />)

    const surface = surfaceOf(container)
    expect(surface.tagName).toBe('SECTION')
    await press(surface)
    expect(onClick).toHaveBeenCalledOnce()
  })
})

describe('FloatingStack', () => {
  it('floats its surfaces one under the other, at the place of the stack, without placing them of their own', () => {
    const { container } = renderWithProviders(
      <FloatingStack placement="top-left" offset="sm" gap="2">
        <FloatingSurface material="glass" size="sm">
          one
        </FloatingSurface>
        <FloatingSurface variant="popover" size="sm">
          two
        </FloatingSurface>
      </FloatingStack>,
    )

    const stack = container.querySelector('[data-slot="floating-stack"]')
    expect(stack).toHaveClass(
      'absolute',
      'z-20',
      'flex',
      'flex-col',
      'items-start',
      'gap-2',
      'top-2',
      'left-2',
    )

    const surfaces = container.querySelectorAll('[data-slot="floating-surface"]')
    expect(surfaces).toHaveLength(2)
    for (const surface of surfaces) {
      // The surface keeps its own look, and nothing of a place: the stack is the one that places.
      expect(surface).toHaveClass('shadow-lg')
      expect(surface).not.toHaveClass('absolute', 'top-2', 'left-2')
    }
  })

  it('runs the surfaces across, and the gap of the spacing scale it is asked for', () => {
    const { container } = renderWithProviders(
      <FloatingStack placement="bottom-right" orientation="horizontal" gap="4">
        <FloatingSurface size="sm">one</FloatingSurface>
        <FloatingSurface size="sm">two</FloatingSurface>
      </FloatingStack>,
    )

    expect(container.querySelector('[data-slot="floating-stack"]')).toHaveClass(
      'flex-row',
      'gap-4',
      'bottom-4',
      'right-4',
    )
  })

  it('places a surface on its own again once it is not inside a stack', () => {
    const { container } = renderWithProviders(<FloatingSurface size="sm">alone</FloatingSurface>)

    expect(container.querySelector('[data-slot="floating-surface"]')).toHaveClass(
      'absolute',
      'bottom-4',
      'right-4',
    )
  })
})
