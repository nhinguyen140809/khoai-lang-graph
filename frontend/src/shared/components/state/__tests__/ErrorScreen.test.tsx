import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { expectText } from '@/test/steps'

import { FailedScreen, NotFoundScreen } from '../ErrorScreen'

describe('NotFoundScreen', () => {
  it('says what does not exist and the way back, over the rising light', async () => {
    const { container } = render(
      <NotFoundScreen
        isPage
        title="Project not found"
        description="No project exists at this address."
        action={<button type="button">All projects</button>}
      />,
    )

    expect(screen.getByRole('heading')).toHaveTextContent('Project not found')
    await expectText('No project exists at this address.')
    expect(screen.getByRole('button')).toHaveTextContent('All projects')
    expect(container.querySelector('main [data-slot=glow]')).not.toBeNull()
  })
})

describe('FailedScreen', () => {
  it('is a page that announces what failed and tries again', () => {
    const onRetry = vi.fn()
    const { container } = render(<FailedScreen message="Failed to load" onRetry={onRetry} />)

    expect(screen.getByRole('alert')).toHaveTextContent('Failed to load')
    expect(container.querySelector('main')).not.toBeNull()
    fireEvent.click(screen.getByRole('button'))
    expect(onRetry).toHaveBeenCalledOnce()
  })
})
