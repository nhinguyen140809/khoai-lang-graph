import { describe, expect, it } from 'vitest'

import { pickMarkup } from '@/shared/lib/markup'
import { fillsOf } from '@/test/markup'

import { placeholderOf, variantOf } from '../../catalog/catalog.utils'
import { faceCatalog } from '../../human-face.constants'
import { drawFace, optionsOf } from '../drawing.utils'

describe('optionsOf', () => {
  it('leaves every part to the seed that the spec and the mood do not name', () => {
    const options = optionsOf('ada', null)

    expect(options.seed).toBe('ada')
    expect(
      Object.keys(options).filter(
        (key) =>
          key.endsWith('Variant') &&
          key !== 'eyesVariant' &&
          key !== 'mouthVariant' &&
          key !== 'eyebrowsVariant',
      ),
    ).toEqual([])
  })

  it('draws the variant of the spec, and makes an optional part appear', () => {
    const spec = { style: 'plain', parts: { hair: 'mohawk', glasses: 'round' }, colors: {} }
    const options = optionsOf('ada', spec)

    expect(options.hairVariant).toBe(variantOf('hair', 'mohawk')?.art)
    expect(options.glassesVariant).toBe(variantOf('glasses', 'round')?.art)
    expect(options.glassesProbability).toBe(100)
    expect(options.hairProbability).toBeUndefined()
  })

  it('draws the mouth of the face beside its eyes, each as a place that the page fills', () => {
    const spec = { style: 'plain', parts: { eyes: 'dots', mouth: 'frown' }, colors: {} }
    const options = optionsOf('ada', spec)

    expect(options.eyesVariant).toBe(variantOf('eyes', 'dots')?.art)
    expect(options.mouthVariant).toBe(variantOf('mouth', 'frown')?.art)
  })

  it('draws no part that the spec says it has none of, though the seed would have drawn it', () => {
    const spec = { style: 'plain', parts: { glasses: null, beard: null }, colors: {} }
    const options = optionsOf('ada', spec)

    expect(options.glassesProbability).toBe(0)
    expect(options.beardProbability).toBe(0)
    expect(options.glassesVariant).toBeUndefined()
  })

  it('skips a name that the catalog does not have', () => {
    const spec = { style: 'plain', parts: { hair: 'no-such-hair', cape: 'red' }, colors: {} }

    expect(
      Object.keys(optionsOf('ada', spec)).filter(
        (key) =>
          key.endsWith('Variant') &&
          key !== 'eyesVariant' &&
          key !== 'mouthVariant' &&
          key !== 'eyebrowsVariant',
      ),
    ).toEqual([])
  })
})

describe('optionsOf', () => {
  it('leaves every part to the seed that the spec and the mood do not name', () => {
    const options = optionsOf('ada', null)

    expect(options.seed).toBe('ada')
    expect(
      Object.keys(options).filter(
        (key) =>
          key.endsWith('Variant') &&
          key !== 'eyesVariant' &&
          key !== 'mouthVariant' &&
          key !== 'eyebrowsVariant',
      ),
    ).toEqual([])
  })

  it('draws the variant of the spec, and makes an optional part appear', () => {
    const spec = { style: 'plain', parts: { hair: 'mohawk', glasses: 'round' }, colors: {} }
    const options = optionsOf('ada', spec)

    expect(options.hairVariant).toBe(variantOf('hair', 'mohawk')?.art)
    expect(options.glassesVariant).toBe(variantOf('glasses', 'round')?.art)
    expect(options.glassesProbability).toBe(100)
    expect(options.hairProbability).toBeUndefined()
  })

  it('draws the mouth of the face beside its eyes, each as a place that the page fills', () => {
    const spec = { style: 'plain', parts: { eyes: 'dots', mouth: 'frown' }, colors: {} }
    const options = optionsOf('ada', spec)

    expect(options.eyesVariant).toBe(variantOf('eyes', 'dots')?.art)
    expect(options.mouthVariant).toBe(variantOf('mouth', 'frown')?.art)
  })

  it('draws no part that the spec says it has none of, though the seed would have drawn it', () => {
    const spec = { style: 'plain', parts: { glasses: null, beard: null }, colors: {} }
    const options = optionsOf('ada', spec)

    expect(options.glassesProbability).toBe(0)
    expect(options.beardProbability).toBe(0)
    expect(options.glassesVariant).toBeUndefined()
  })

  it('skips a name that the catalog does not have', () => {
    const spec = { style: 'plain', parts: { hair: 'no-such-hair', cape: 'red' }, colors: {} }

    expect(
      Object.keys(optionsOf('ada', spec)).filter(
        (key) =>
          key.endsWith('Variant') &&
          key !== 'eyesVariant' &&
          key !== 'mouthVariant' &&
          key !== 'eyebrowsVariant',
      ),
    ).toEqual([])
  })
})

describe('the picture of a face', () => {
  it('is cropped to the head, has no size of its own and no use of a part to place', () => {
    const tree = drawFace('ada', null)

    const [root] = tree
    expect(root?.tag).toBe('svg')
    expect(root?.attributes.viewBox).toBe('0 0 980 980')
    expect(root?.attributes.width).toBeUndefined()
    expect(root?.attributes.height).toBeUndefined()
    expect(pickMarkup(tree, (node) => node.tag === 'use')).toEqual([])
  })

  it('puts the eyes that it is given in the place of the eyes', () => {
    const tree = drawFace('ada', { style: 'plain', parts: { eyes: 'variant02' }, colors: {} })
    const slots = pickMarkup(tree, (node) => node.attributes.id === 'human-face-eyes-slot')
    expect(slots).toHaveLength(1)
    expect(slots[0]?.children).toEqual([])
  })

  it('is painted with the custom properties of the tokens, and keeps no stand-in color', () => {
    const tree = drawFace('ada', {
      style: 'plain',
      palette: 'ink',
      parts: {},
      colors: { hair: 'auburn' },
    })
    const fills = fillsOf(tree)
    expect(fills).toContain('var(--human-face-hair-auburn)')
    for (const { role } of faceCatalog.colors) {
      expect(fills).not.toContain(placeholderOf(role))
    }
  })

  it('is drawn once for the same seed, spec and drawing', () => {
    expect(drawFace('ada', null)).toBe(drawFace('ada', null))
  })

  it('is a different face for another seed', () => {
    expect(drawFace('ada', null)).not.toBe(drawFace('bob', null))
  })
})
