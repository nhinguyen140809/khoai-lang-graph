import { describe, expect, it } from 'vitest'

import { randomOf } from '@/shared/lib/seed'

import { faceCatalog } from '../../human-face.constants'
import { variantsFitting } from '../catalog.utils'
import { randomSpec } from '../spec.utils'

describe('randomSpec', () => {
  it('gives a masculine or neutral face no lip color, and some feminine faces one that their palette lists', () => {
    const masculine = Array.from({ length: 30 }, (_unused, round) =>
      randomSpec({ gender: ['masculine'] }, randomOf(`m${String(round)}`)),
    )
    const feminine = Array.from({ length: 30 }, (_unused, round) =>
      randomSpec({ gender: ['feminine'] }, randomOf(`f${String(round)}`)),
    )
    const worn = feminine.filter(({ colors }) => colors.mouth !== undefined)

    const neutral = Array.from({ length: 30 }, (_unused, round) =>
      randomSpec({ gender: ['neutral'] }, randomOf(`n${String(round)}`)),
    )

    expect(masculine.every(({ colors }) => colors.mouth === undefined)).toBe(true)
    expect(neutral.every(({ colors }) => colors.mouth === undefined)).toBe(true)
    expect(worn.length).toBeGreaterThan(0)
    expect(worn.length).toBeLessThan(feminine.length)
    for (const { palette, colors } of worn) {
      const lips = faceCatalog.palettes.find((candidate) => candidate.key === palette)?.lips
      expect(lips).toContain(colors.mouth)
    }
  })

  it('gives a teen a head that fits a teen', () => {
    for (let round = 0; round < 30; round += 1) {
      const { parts } = randomSpec({ age: ['teen'] }, randomOf(`t${String(round)}`))

      expect(['oval', 'round', 'wide', 'pointed-chin']).toContain(parts.head)
      expect(parts.beard ?? null).toBeNull()
    }
  })

  it('draws only variants that fit what is asked', () => {
    const wanted = { gender: ['masculine'], age: ['elder'] }
    for (let round = 0; round < 20; round += 1) {
      const { parts } = randomSpec(wanted, randomOf(`round-${String(round)}`))

      for (const [part, key] of Object.entries(parts)) {
        if (key === null) continue
        expect(variantsFitting(part, wanted).map((variant) => variant.key)).toContain(key)
      }
    }
  })

  it('gives a variant for every part that a face has to have, and a token that the catalog has', () => {
    const { parts, colors, palette } = randomSpec({}, randomOf('x'))

    expect(faceCatalog.palettes.map(({ key }) => key)).toContain(palette)

    for (const part of faceCatalog.parts.filter(({ optional }) => !optional)) {
      expect(parts[part.key], part.key).toBeDefined()
    }
    for (const [role, token] of Object.entries(colors)) {
      expect(
        faceCatalog.colors.find((color) => color.role === role)?.tokens.map(({ key }) => key),
      ).toContain(token)
    }
  })

  it('takes a palette that fits the ages asked, so a child has no white hair', () => {
    for (let round = 0; round < 30; round += 1) {
      const { palette } = randomSpec({ age: ['child'] }, randomOf(`c${String(round)}`))
      const tokens = faceCatalog.palettes.find(({ key }) => key === palette)?.tokens

      expect(tokens?.hair).not.toBe('white')
      expect(tokens?.hair).not.toBe('gray')
    }
  })

  it('gives a child of seven to ten a round head, a simple hairstyle and eyes without lashes', () => {
    for (let round = 0; round < 40; round += 1) {
      const { parts } = randomSpec({ age: ['child'] }, randomOf(`k${String(round)}`))

      expect(parts.head).toBe('round')
      expect(parts.hair).not.toBe('top-bun')
      expect(parts.eyes).not.toMatch(/lashes|lashed/)
      expect(parts.beard ?? null).toBeNull()
      expect(parts.earrings ?? null).toBeNull()
    }
  })

  it('gives a child no lipstick, only the pinks that are natural', () => {
    const lips = Array.from(
      { length: 60 },
      (_unused, round) =>
        randomSpec({ gender: ['feminine'], age: ['child'] }, randomOf(`l${String(round)}`)).colors
          .mouth,
    ).filter((token) => token !== undefined)

    for (const token of lips) expect(['rose', 'coral']).toContain(token)
  })

  it('gives glasses that fit the age: no sunglasses or reading glasses for a child', () => {
    const glasses = variantsFitting('glasses', { age: ['child'] }).map(({ key }) => key)

    expect(glasses).toEqual(['round', 'rounded-rect'])
    expect(variantsFitting('glasses', { age: ['teen'] }).map(({ key }) => key)).not.toContain(
      'half-rim',
    )
  })

  it('gives no mouth of a smirk, a grimace or a clenched jaw to a child', () => {
    const mouths = variantsFitting('mouth', { age: ['child'] }).map(({ key }) => key)

    for (const key of ['smirk-lips', 'half-smirk', 'wry', 'grimace', 'clenched-teeth']) {
      expect(mouths).not.toContain(key)
    }
    expect(mouths).toContain('tongue-out')
  })

  it('gives no curls of a woman to a man, and lashes only to women', () => {
    expect(variantsFitting('hair', { gender: ['masculine'] }).map(({ key }) => key)).not.toContain(
      'big-curls',
    )
    expect(variantsFitting('eyes', { gender: ['masculine'] }).map(({ key }) => key)).not.toContain(
      'winged-lashes',
    )
  })

  it('gives a child no oval head and no bald hair', () => {
    for (let round = 0; round < 30; round += 1) {
      const { parts } = randomSpec({ age: ['child'] }, randomOf(`h${String(round)}`))

      expect(parts.head).not.toBe('oval')
      expect(parts.hair).not.toMatch(/^bald-side/)
    }
  })

  it('is the same for the same source, and varies with it', () => {
    const faces = (text: string) => JSON.stringify(randomSpec({}, randomOf(text)))

    expect(faces('a')).toBe(faces('a'))
    expect(faces('a')).not.toBe(faces('b'))
  })

  it('says that a face has none of the optional parts that it does not have', () => {
    const { parts } = randomSpec({}, randomOf('x'))

    for (const part of faceCatalog.parts.filter(({ optional }) => optional)) {
      expect(parts, part.key).toHaveProperty(part.key)
    }
  })

  it('does not give an optional part to every face', () => {
    const had = Array.from(
      { length: 40 },
      (_unused, round) =>
        (randomSpec({}, randomOf(`r${String(round)}`)).parts.glasses ?? null) !== null,
    )

    expect(had).toContain(true)
    expect(had).toContain(false)
  })
})
