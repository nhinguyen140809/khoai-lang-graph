import { Avatar, Style } from '@dicebear/core'
import { describe, expect, it } from 'vitest'

import { element, pickMarkup } from '@/shared/lib/markup'

import { placeholderOf, tokenVar } from '../../catalog/catalog.utils'
import { faceArt, faceCatalog } from '../../human-face.constants'
import { eyesSlotId, faceTree, layerOf, mouthSlotId, paintTokens } from '../markup.utils'

const style = new Style(faceArt)
const avatarOf = (options: Record<string, unknown>) => new Avatar(style, options).toString()

describe('faceTree', () => {
  const tree = faceTree(avatarOf({ seed: 'ada' }))
  const [root] = tree

  it('is one svg, cropped to the head, with no size of its own and no use of a part to place', () => {
    expect(root?.tag).toBe('svg')
    expect(root?.attributes.viewBox).toBe('0 0 980 980')
    expect(root?.attributes.width).toBeUndefined()
    expect(root?.attributes.height).toBeUndefined()
    expect(root?.attributes.class).toBe('size-full')
    expect(pickMarkup(tree, (node) => node.tag === 'use')).toEqual([])
  })

  it('keeps the masks that a part is cut by, so that a part that refers to one is drawn whole', () => {
    const bearded = faceTree(
      avatarOf({ seed: 'q', beardVariant: 'variant01', beardProbability: 100 }),
    )
    const masks = pickMarkup(bearded, (node) => node.tag === 'mask')

    expect(masks.length).toBeGreaterThan(0)
    expect(pickMarkup(bearded, (node) => node.attributes.mask !== undefined).length).toBe(
      masks.length,
    )
  })

  it('puts the place of the eyes and of the mouth in the drawing, as places to fill', () => {
    expect(pickMarkup(tree, (node) => node.attributes.id === eyesSlotId)).toHaveLength(1)
    expect(pickMarkup(tree, (node) => node.attributes.id === mouthSlotId)).toHaveLength(1)
  })
})

describe('paintTokens', () => {
  it('paints each role with its token, over the stand-in color of the art', () => {
    const painted = paintTokens([element('path', { d: 'M0', fill: placeholderOf('skin') })], {
      skin: 'umber',
    })

    expect(painted[0]?.attributes.fill).toBe(tokenVar('skin', 'umber'))
  })
})

describe('layerOf', () => {
  it('draws the paths of the art of a part, painted with the stand-in color of its role', () => {
    const art = faceCatalog.parts.find((part) => part.key === 'mouth')?.variants[0]?.art ?? ''
    const layer = layerOf('mouth', art)

    expect(layer.length).toBeGreaterThan(0)
    for (const node of layer) {
      expect(node.tag).toBe('path')
      expect(node.attributes.fill).toBe(placeholderOf('mouth'))
    }
  })

  it('draws nothing for an art that the part does not have', () => {
    expect(layerOf('mouth', 'no-such-art')).toEqual([])
  })
})
