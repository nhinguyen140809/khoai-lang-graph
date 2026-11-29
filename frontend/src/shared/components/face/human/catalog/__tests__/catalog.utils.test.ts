import { describe, expect, it } from 'vitest'

import { faceCatalog } from '../../human-face.constants'
import {
  paletteOf,
  palettesFitting,
  partOf,
  placeholderOf,
  tokensOf,
  variantsFitting,
} from '../catalog.utils'

describe('placeholderOf', () => {
  it('gives every role a stand-in color of its own', () => {
    const colors = faceCatalog.colors.map(({ role }) => placeholderOf(role))

    expect(new Set(colors).size).toBe(colors.length)
    expect(colors.every((color) => /^#[0-9a-f]{6}$/.test(color))).toBe(true)
  })
})

describe('tokensOf', () => {
  it('takes the colors of one natural palette by the seed, which go together', () => {
    const palette = paletteOf(null, 'ada')
    const tokens = tokensOf(null, 'ada')

    expect(palette?.key).not.toBe('ink')
    expect(tokens.skin).toBe(palette?.tokens.skin)
    expect(tokens.hair).toBe(palette?.tokens.hair)
    expect(tokens.eyes).toBe(palette?.tokens.eyes)
  })

  it('takes the palette that the spec names, black on white for the palette of ink', () => {
    const tokens = tokensOf({ style: 'plain', palette: 'ink', parts: {}, colors: {} }, 'ada')

    expect(tokens.skin).toBe('paper')
    expect(tokens.hair).toBe('ink-black')
  })

  it('takes a token that the spec names over the palette, and the palette for a name that the role does not have', () => {
    const spec = {
      style: 'plain',
      palette: 'fair-blond-blue',
      parts: {},
      colors: { skin: 'umber', hair: 'sky-blue' },
    }

    expect(tokensOf(spec, 'ada').skin).toBe('umber')
    expect(tokensOf(spec, 'ada').hair).toBe('blond')
    expect(tokensOf(spec, 'ada').eyes).toBe('blue')
  })
})

describe('the palettes', () => {
  it('pair no deep skin with gray or blue eyes, and no young face with white hair', () => {
    const deep = faceCatalog.palettes.filter(({ tokens }) =>
      ['warm-deep', 'umber', 'umber-deep'].includes(tokens.skin ?? ''),
    )

    for (const { key, tokens } of deep) {
      expect(['gray', 'blue', 'green'], key).not.toContain(tokens.eyes)
    }
    for (const { key, tokens, tags } of faceCatalog.palettes) {
      if (tokens.hair === 'white') expect(tags.age, key).toEqual(['elder'])
    }
  })

  it('list lip colors that show on the skin, and only for faces that may wear them', () => {
    const lipsOf = (key: string) =>
      faceCatalog.palettes.find((palette) => palette.key === key)?.lips

    for (const { key, tokens, lips = [] } of faceCatalog.palettes) {
      const lip = faceCatalog.colors.find(({ role }) => role === 'mouth')?.tokens ?? []
      for (const name of lips) {
        expect(lip.find(({ key: tokenKey }) => tokenKey === name)?.tags?.gender, key).not.toContain(
          'masculine',
        )
      }
      if (['warm-deep', 'umber', 'umber-deep'].includes(tokens.skin ?? '')) {
        expect(
          lips.filter((name) => !['red', 'tangerine', 'brick'].includes(name)),
          key,
        ).toEqual([])
      }
    }
    expect((lipsOf('deep-black-brown') ?? []).length).toBeGreaterThan(1)
  })

  it('give only a teen hair that is dyed', () => {
    const dyed = ['pink', 'blue', 'purple', 'green', 'teal', 'orange']
    for (const { key, tokens, tags } of faceCatalog.palettes) {
      if (dyed.includes(tokens.hair ?? '')) expect(tags.age, key).toEqual(['teen'])
    }
  })

  it('are some for the ages asked, and only for them', () => {
    expect(palettesFitting({ age: ['elder'] }).length).toBeGreaterThan(
      palettesFitting({ age: ['child'] }).length,
    )
    expect(palettesFitting({ age: ['child'] }).map(({ tokens }) => tokens.hair)).not.toContain(
      'white',
    )
  })
})

describe('tokensOf for the background', () => {
  it('takes a pastel by the seed, the same one each time, and another seed may take another', () => {
    const backgrounds = ['ada', 'bob', 'chi', 'dara', 'eli', 'fay'].map(
      (seed) => tokensOf(null, seed).background,
    )

    expect(tokensOf(null, 'ada').background).toBe(tokensOf(null, 'ada').background)
    expect(new Set(backgrounds).size).toBeGreaterThan(1)
  })

  it('takes the one that the spec names', () => {
    const spec = { style: 'plain', parts: {}, colors: { background: 'mint' } }

    expect(tokensOf(spec, 'ada').background).toBe('mint')
  })
})

describe('the gender tags', () => {
  it('give neutral only to what fits women and men alike, which is a few of the hair and none of the beards', () => {
    const neutralHair = variantsFitting('hair', { gender: ['neutral'] })

    expect(neutralHair.length).toBeGreaterThan(0)
    expect(neutralHair.length).toBeLessThan(15)
    for (const { key, tags } of neutralHair) {
      expect(tags.gender, key).toEqual(expect.arrayContaining(['feminine', 'masculine']))
    }
    expect(variantsFitting('beard', { gender: ['neutral'] })).toEqual([])
  })
})

describe('variantsFitting', () => {
  it('keeps the variants that have one of the values asked for each kind of tag', () => {
    const fits = variantsFitting('hair', { gender: ['masculine'], age: ['adult'] })

    expect(fits.length).toBeGreaterThan(0)
    expect(fits.every((variant) => variant.tags.gender?.includes('masculine'))).toBe(true)
    expect(fits.length).toBeLessThan(partOf('hair')?.variants.length ?? 0)
  })

  it('keeps every variant when nothing is asked', () => {
    expect(variantsFitting('mouth', {})).toHaveLength(partOf('mouth')?.variants.length ?? -1)
  })

  it('finds nothing of a part that the catalog does not have', () => {
    expect(variantsFitting('cape', {})).toEqual([])
  })
})
