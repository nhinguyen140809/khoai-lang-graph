import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { BackgroundArea } from '../BackgroundArea'

describe('BackgroundArea', () => {
  it('holds its content over its background, and gives the background what it needs', () => {
    const { container } = render(
      <BackgroundArea background={<div data-testid="background" />} className="flex">
        <p>Content</p>
      </BackgroundArea>,
    )

    const area = container.firstElementChild
    expect(area).toHaveClass('relative', 'isolate', 'overflow-hidden', 'bg-background', 'flex')
    expect(area?.firstElementChild).toHaveAttribute('data-testid', 'background')
    expect(area).toHaveTextContent('Content')
  })

  it('can be a landmark', () => {
    const { container } = render(
      <BackgroundArea as="main" background={null}>
        <p>Content</p>
      </BackgroundArea>,
    )

    expect(container.querySelector('main')).not.toBeNull()
  })
})
