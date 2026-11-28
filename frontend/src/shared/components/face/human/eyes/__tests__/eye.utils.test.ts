import { describe, expect, it } from 'vitest'

import { element, pickMarkup } from '@/shared/lib/markup'
import { nodesWithClass } from '@/test/markup'

import { tokenVar, variantOf } from '../../catalog/catalog.utils'
import { paintTokens } from '../../markup/markup.utils'
import { eyesMiddleY, eyesMidline } from '../eye.constants'
import { eyeLayer, eyeShapeOf, eyesOf, familyOf, spotOf } from '../eye.utils'

describe('the eyes of a face', () => {
  it('are the ones that the spec names, or else some by the seed', () => {
    const spec = { style: 'plain', parts: { eyes: 'dots' }, colors: {} }

    expect(eyesOf('ada', spec)).toBe('dots')
    expect(eyesOf('ada', null)).toBe(eyesOf('ada', null))
    expect(variantOf('eyes', eyesOf('bob', null))).toBeDefined()
    expect(eyesOf('ada', { style: 'plain', parts: { eyes: 'none-such' }, colors: {} })).toBe(
      eyesOf('ada', null),
    )
  })

  it('are of a family, but for the few that no family has', () => {
    expect(familyOf('lashed-round')?.key).toBe('round')
    expect(familyOf('round-open')?.key).toBe('narrow')
    expect(familyOf('lashed-glance')?.key).toBe('framed')
    expect(familyOf('winged-lashes')?.key).toBe('winged')
    expect(familyOf('lashes-up')?.key).toBe('thick-lashes')
    expect(familyOf('lashes-brow')?.key).toBe('double-lid')
    expect(familyOf('closed-lines')?.key).toBe('lined')
    expect(familyOf('hearts')).toBeUndefined()
  })
})

describe('eyeShapeOf', () => {
  it('gives the eyes of the face when they are asked to rest', () => {
    expect(eyeShapeOf('round-open', 'rest', 3)).toEqual({
      variant: 'round-open',
      isFlipped: false,
      look: null,
    })
  })

  it('gives an eye of the kind asked from the family of the eyes, another than their own', () => {
    const shut = eyeShapeOf('round-open', 'shut', 0)
    const open = eyeShapeOf('round-open', 'open', 1)

    expect(familyOf('round-open')?.members.some((member) => member.variant === shut.variant)).toBe(
      true,
    )
    expect(open.variant).not.toBe('round-open')
    expect(familyOf('round-open')?.members.map((member) => member.variant)).toContain(open.variant)
  })

  it('keeps the drawing of an eye that is the only open one of its family, and shares its shut eyes', () => {
    expect(eyeShapeOf('winged-lashes', 'open', 0).variant).toBe('winged-lashes')
    expect(eyeShapeOf('lashes-up', 'open', 0).variant).toBe('lashes-up')
    expect(eyeShapeOf('closed-lines', 'open', 0).variant).toBe('closed-lines')
    expect(eyeShapeOf('winged-lashes', 'shut', 0).variant).toBe('squint')
    expect(eyeShapeOf('closed-lines', 'smile', 0).variant).toBe('relaxed-arcs')
  })

  it('turns an eye of a smile upside down, so that a bowl is an arch', () => {
    expect(eyeShapeOf('round-open', 'smile', 0).isFlipped).toBe(true)
  })

  it('gives the same eye to two eyes that are asked the same', () => {
    expect(eyeShapeOf('lined-open', 'half', 7)).toEqual(eyeShapeOf('lined-open', 'half', 7))
  })

  it('gives an open eye for a kind that the family has none of, and keeps the eyes of a face with no family', () => {
    expect(eyeShapeOf('lined-open', 'wide', 0).variant).not.toBe('lined-open')
    expect(eyeShapeOf('hearts', 'shut', 0)).toEqual({
      variant: 'hearts',
      isFlipped: false,
      look: null,
    })
  })
})

describe('spotOf', () => {
  it('says where the iris of each eye is, and none for an eye that has no iris', () => {
    const spot = spotOf('round-open', 'left')

    expect(spot?.size).toBeGreaterThan(0)
    expect(spotOf('round-open', 'left')?.x).toBeLessThan(eyesMidline)
    expect(spotOf('round-open', 'right')?.x).toBeGreaterThan(eyesMidline)
    expect(spotOf('closed-lines', 'left')).toBeNull()
    expect(spotOf('no-such-eyes', 'left')).toBeNull()
  })
})

describe('eyeLayer', () => {
  const shown = { isFlipped: false, hasIris: true }

  it('has the iris moved by the gaze alone, over an eyeline that is always black', () => {
    const tree = paintTokens(eyeLayer('variant04', 'x', shown), { eyes: 'blue' })

    const [moved] = nodesWithClass(tree, 'human-face-gaze')
    expect(
      pickMarkup([moved ?? element('g')], (node) => node.tag === 'path').map(
        ({ attributes }) => attributes.fill,
      ),
    ).toEqual(expect.arrayContaining([tokenVar('eyes', 'blue')]))
    const [lid] = nodesWithClass(tree, 'human-face-lid')
    expect(
      pickMarkup([lid ?? element('g')], (node) => node.tag === 'path').map(
        ({ attributes }) => attributes.fill,
      ),
    ).toEqual(['black'])
  })

  it('cuts the iris by the shape of the whole eye wherever it looks', () => {
    const tree = eyeLayer('variant02', 'the-clip', shown)

    const clip = pickMarkup(tree, (node) => node.tag === 'clipPath')
    expect(clip.map(({ attributes }) => attributes.id)).toEqual(['the-clip'])
    const cut = pickMarkup(tree, (node) => node.attributes['clip-path'] === 'url(#the-clip)')
    expect(cut.map(({ tag }) => tag)).toEqual(['g'])
    expect(nodesWithClass(cut, 'human-face-look')).toHaveLength(1)
  })

  it('moves the gleam of the eye with the iris', () => {
    const tree = eyeLayer('variant03', 'x', shown)

    const [gaze] = nodesWithClass(tree, 'human-face-gaze')
    expect(
      pickMarkup([gaze ?? element('g')], (node) => node.attributes.fill === 'white'),
    ).toHaveLength(1)
  })

  it('turns an eye upside down about its middle when it is flipped', () => {
    const tree = eyeLayer('variant03', 'x', { isFlipped: true, hasIris: true })

    expect(
      pickMarkup(tree, (node) => node.attributes.transform !== undefined).map(
        ({ attributes }) => attributes.transform,
      ),
    ).toEqual([`translate(0 ${String(eyesMiddleY * 2)}) scale(1 -1)`])
  })

  it('moves the iris up or down in the lid with a group of its own, apart from the gaze', () => {
    const tree = eyeLayer('variant04', 'x', shown)

    expect(nodesWithClass(tree, 'human-face-look')).toHaveLength(1)
    expect(
      nodesWithClass(
        pickMarkup(tree, (node) => node.attributes.class === 'human-face-look'),
        'human-face-gaze',
      ),
    ).toHaveLength(1)
  })

  it('has no iris for an eye whose iris stays in place while the lids change', () => {
    const tree = eyeLayer('variant04', 'x', { isFlipped: false, hasIris: false })

    expect(nodesWithClass(tree, 'human-face-gaze')).toEqual([])
  })

  it('has an iris that settles in from another eye about the middle of its own', () => {
    const tree = eyeLayer('variant04', 'x', { ...shown, settleAt: { x: 3, y: 4 } })

    const [settle] = nodesWithClass(tree, 'human-face-settle')
    expect(settle?.attributes.style).toBe('transform-origin: 3px 4px')
  })

  it('draws nothing for an eye that the art does not have', () => {
    expect(eyeLayer('no-such-art', 'x', shown)).toEqual([])
  })
})
