import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { ViewProvider } from '@/shared/lib/view'
import { renderWithProviders } from '@/test/render'

import { ProjectNotFound } from '../ProjectNotFound'

describe('ProjectNotFound', () => {
  it.each([
    { view: 'user', glows: true },
    { view: 'developer', glows: false },
  ] as const)(
    'says the project is missing, with a background of its own only in the user view: $view',
    ({ view, glows }) => {
      const { container } = renderWithProviders(
        <ViewProvider value={view}>
          <ProjectNotFound />
        </ViewProvider>,
      )

      expect(screen.getByRole('heading')).toHaveTextContent('Project not found')
      expect(screen.getByRole('link')).toHaveTextContent('All projects')
      expect(container.querySelector('[data-slot=glow]') !== null).toBe(glows)
    },
  )
})
