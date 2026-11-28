import { describe, expect, it } from 'vitest'

import { renderWithProviders } from '@/test/render'
import { expectText } from '@/test/steps'

import { ThumbnailsCard } from '../components/cards/identity/ThumbnailsCard'

describe('ThumbnailsCard', () => {
  it('draws every look of a thumbnail, in a grid and in a list, with the marks of their callsites', async () => {
    renderWithProviders(<ThumbnailsCard />)

    for (const title of [
      'Folder',
      'Page',
      'Diagram with icon',
      'Icon sm',
      'Icon md',
      'Icon lg',
      'Face sm',
      'Face md',
      'Face lg',
      'Folder sm',
      'Folder md',
      'Folder lg',
      'Portrait sm',
      'Portrait md',
      'Portrait lg',
      'Minh, a persona',
      'Portrait of Minh',
    ]) {
      await expectText(title)
    }
  })

  it('draws the face a callsite passes inside the mark slot of its thumbnail', () => {
    const { container } = renderWithProviders(<ThumbnailsCard />)

    const faces = container.querySelectorAll('[data-slot="human-face"]')
    expect(faces.length).toBeGreaterThan(0)
    for (const face of faces) {
      expect(face.closest('[data-slot="thumbnail-mark"]')).not.toBeNull()
    }
    const looks = new Set(
      [...container.querySelectorAll('[data-look]')].map((node) => node.getAttribute('data-look')),
    )
    expect(looks).toEqual(new Set(['folder', 'text', 'diagram', 'portrait']))
  })
})
