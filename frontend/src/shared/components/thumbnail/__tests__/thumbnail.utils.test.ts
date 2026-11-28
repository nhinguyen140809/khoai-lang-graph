import { describe, expect, it } from 'vitest'

import { paletteColors } from '@/shared/lib/palette'

import { thumbnailStyleOf } from '../thumbnail.utils'

describe('thumbnailStyleOf', () => {
  it('gives the same color of the palette for the same seed', () => {
    const style = thumbnailStyleOf('persona') as Record<string, string>

    expect(paletteColors).toContain(style['--thumbnail-color'])
    expect(thumbnailStyleOf('persona')).toEqual(style)
  })

  it('carries the color of the paper a callsite names, and paper white when it names none', () => {
    expect(thumbnailStyleOf('persona', '#fde68a')).toMatchObject({ '--thumbnail-paper': '#fde68a' })

    const style = thumbnailStyleOf('persona') as Record<string, string>
    expect(style['--thumbnail-paper']).toBe('#fff')
  })
})
