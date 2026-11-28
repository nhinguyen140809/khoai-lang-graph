import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { pressButton } from '@/test/steps'

import { Button, buttonVariants } from '../button'

describe('Button text variant', () => {
  it('is words with no fill, border or movement in any state, which only change color', () => {
    const classes = buttonVariants({ variant: 'text' })

    expect(classes).toContain('hover:text-foreground')
    expect(classes).toContain('aria-expanded:text-foreground')
    expect(classes).not.toMatch(/(^|\s)(hover:|aria-expanded:|active:)?bg-(?!clip)/)
    expect(classes).toContain('active:translate-y-0')
  })

  it('takes the strong color of a tone when it has one', () => {
    expect(buttonVariants({ variant: 'text', color: 'destructive' })).toContain(
      'hover:text-(--tone-strong)',
    )
  })

  it('is a button that can be pressed', async () => {
    let pressed = 0
    render(
      <Button
        variant="text"
        onClick={() => {
          pressed += 1
        }}
      >
        +2 items
      </Button>,
    )

    await pressButton('+2 items')

    expect(pressed).toBe(1)
    expect(screen.getByRole('button')).toHaveAttribute('data-variant', 'text')
  })
})

describe('Button materials', () => {
  it('takes a material as its fill, which no state replaces', () => {
    for (const material of ['glass', 'mist', 'frost'] as const) {
      const classes = buttonVariants({ variant: material })

      expect(classes).toContain(`surface-${material}`)
      // The material carries a light edge, and the state lies over the fill, a veil, and never
      // replaces it.
      expect(classes).toContain('border-foreground/10')
      expect(classes).toContain('hover:bg-[linear-gradient(var(--tone-soft),var(--tone-soft))]')
    }
  })
})
