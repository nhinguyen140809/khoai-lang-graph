import { createElement } from 'react'
import { describe, expect, it } from 'vitest'

import { renderMarkup } from '../render.utils'
import { parseMarkup } from '../tree.utils'

describe('renderMarkup', () => {
  it('makes elements of the tags of a drawing, with their attributes in the names of React', () => {
    const [element] = renderMarkup(parseMarkup('<g class="a" clip-path="x"><path d="M0"/></g>'))

    expect(JSON.stringify(element)).toContain('"className":"a"')
    expect(JSON.stringify(element)).toContain('"clipPath":"x"')
  })

  it('makes the style of an element an object', () => {
    expect(JSON.stringify(renderMarkup(parseMarkup('<mask style="mask-type:alpha"/>')))).toContain(
      '"style":{"maskType":"alpha"}',
    )
  })

  it('fills the places of a drawing with what they are given, passing the place along', () => {
    const places: (string | undefined)[] = []
    const [filled] = renderMarkup(parseMarkup('<g id="place" data-place="translate(1 2)"/>'), {
      place: (place) => {
        places.push(place)
        return createElement('path', { d: 'M0' })
      },
    })

    expect(places).toEqual(['translate(1 2)'])
    expect(JSON.stringify(filled)).toContain('"d":"M0"')
  })
})
