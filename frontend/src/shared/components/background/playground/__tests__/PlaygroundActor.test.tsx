import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { Tone } from '@/shared/lib/tone'

import { usePlaygroundTone } from '../hooks/usePlaygroundTone'
import { PlaygroundActor } from '../PlaygroundActor'
import { PlaygroundBackground } from '../PlaygroundBackground'

const slot = (container: HTMLElement, name: string) =>
  container.querySelector(`[data-slot="playground-${name}"]`)

/** Who asks the playground for a tone for as long as it shows. */
function Asker({ tone }: { tone: Tone }) {
  usePlaygroundTone(tone)
  return null
}

describe('PlaygroundActor', () => {
  it('shows its figure with what it says beside it and its name under it', () => {
    const { container } = render(
      <PlaygroundActor name="Analyst" bubble="Reading the interviews.">
        <span data-testid="figure" />
      </PlaygroundActor>,
    )

    expect(slot(container, 'actor')).toHaveTextContent('Reading the interviews.Analyst')
    expect(container.querySelector('[data-testid="figure"]')).not.toBeNull()
  })

  it('says on the side that it is told is free', () => {
    const { container } = render(
      <PlaygroundActor bubble="Hello." bubbleSide="left">
        <span />
      </PlaygroundActor>,
    )

    expect(slot(container, 'bubble')).toHaveAttribute('data-side', 'left')
  })

  it('bobs while it glides, and keeps still when it is told to', () => {
    const { container, rerender } = render(
      <PlaygroundActor gait="glide">
        <span />
      </PlaygroundActor>,
    )
    expect(container.querySelector('.motion-safe\\:animate-playground-bob')).not.toBeNull()

    rerender(
      <PlaygroundActor gait="glide" isStill>
        <span />
      </PlaygroundActor>,
    )

    expect(container.querySelector('.motion-safe\\:animate-playground-bob')).toBeNull()
  })
})

describe('PlaygroundBackground', () => {
  it('is a layer behind the page with a ground drawn in lines, hidden from assistive technology', () => {
    const { container } = render(<PlaygroundBackground className="fixed" />)

    const background = slot(container, 'background')
    expect(background).toHaveAttribute('aria-hidden', 'true')
    expect(background).toHaveClass('fixed', '-z-10')
    expect(background?.querySelectorAll('line').length).toBeGreaterThan(0)
  })

  it('takes the tone asked of it, and gives it up when who asked has gone', () => {
    const { container, rerender } = render(
      <>
        <PlaygroundBackground />
        <Asker tone="success" />
      </>,
    )
    expect(slot(container, 'background')).toHaveAttribute('data-tone', 'success')
    expect(slot(container, 'tint')).not.toHaveClass('opacity-0')

    rerender(<PlaygroundBackground />)

    expect(slot(container, 'background')).not.toHaveAttribute('data-tone')
    expect(slot(container, 'tint')).toHaveClass('opacity-0')
  })

  it('keeps its own colors for a tone that its tints leave out', () => {
    const { container } = render(
      <>
        <PlaygroundBackground />
        <Asker tone="neutral" />
      </>,
    )

    expect(slot(container, 'background')).not.toHaveAttribute('data-tone')
  })

  it('colors a tone as strongly as the tints it is given say, in each theme', () => {
    const { container } = render(
      <>
        <PlaygroundBackground tints={{ warning: { light: 0.2, dark: 0.3 } }} />
        <Asker tone="warning" />
      </>,
    )

    expect(slot(container, 'background')).toHaveStyle({
      '--playground-strength-light': '0.2',
      '--playground-strength-dark': '0.3',
    })
  })
})
