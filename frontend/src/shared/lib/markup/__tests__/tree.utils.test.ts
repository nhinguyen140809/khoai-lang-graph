import { describe, expect, it } from 'vitest'

import { allNodesOf } from '@/test/markup'

import type { MarkupNode } from '../markup.types'
import {
  element,
  expandUses,
  ownMarkupIds,
  parseMarkup,
  pickMarkup,
  withAttributes,
} from '../tree.utils'

describe('parseMarkup', () => {
  it('makes a tree of the tags that open and close, holding the ones between them', () => {
    const tree = parseMarkup('<g id="a"><path d="M0"/><g id="b"><path d="M1"/></g></g>')

    expect(tree).toEqual([
      {
        tag: 'g',
        attributes: { id: 'a' },
        children: [
          { tag: 'path', attributes: { d: 'M0' }, children: [] },
          {
            tag: 'g',
            attributes: { id: 'b' },
            children: [{ tag: 'path', attributes: { d: 'M1' }, children: [] }],
          },
        ],
      },
    ])
  })

  it('leaves out text, and a tag that is not closed with what it holds', () => {
    expect(parseMarkup('<g><path d="M0"/>text<g></g></g>')).toEqual([
      {
        tag: 'g',
        attributes: {},
        children: [
          { tag: 'path', attributes: { d: 'M0' }, children: [] },
          { tag: 'g', attributes: {}, children: [] },
        ],
      },
    ])

    expect(parseMarkup('<g><path d="M0"/>')).toEqual([])
  })

  it('takes the attributes of a tag as they are written, a name with a dash among them', () => {
    const [node] = parseMarkup('<path d="M0" clip-path="url(#c)" fill-rule="evenodd"/>')

    expect(node?.attributes).toEqual({ d: 'M0', 'clip-path': 'url(#c)', 'fill-rule': 'evenodd' })
  })
})

describe('pickMarkup', () => {
  const tree = parseMarkup(
    '<g><path class="a" d="M0"/><g><path class="b" d="M1"/><path class="a" d="M2"/></g></g>',
  )

  it('takes the elements at any depth that the function picks, whole', () => {
    const picked = pickMarkup(tree, (node) => node.attributes.class === 'a')

    expect(picked.map(({ attributes }) => attributes.d)).toEqual(['M0', 'M2'])
  })
})

describe('withAttributes', () => {
  it('replaces the attributes of every element, keeping the tree', () => {
    const painted = withAttributes(
      parseMarkup('<g fill="red"><path fill="blue"/></g>'),
      ({ attributes }) => ({ ...attributes, fill: 'green' }),
    )

    expect(allNodesOf(painted).map((node) => node.attributes.fill)).toEqual(['green', 'green'])
  })
})

describe('expandUses', () => {
  const defs = new Map([
    ['eyes-1', parseMarkup('<path d="M0"/><path d="M1"/>')],
    ['beard', parseMarkup('<path d="M2"/>')],
  ] as const)

  it('stands a use in for what it names, at the place that the transform gives it', () => {
    const [tree] = expandUses(parseMarkup('<use transform="translate(2 3)" href="#eyes-1"/>'), defs)

    expect(tree).toEqual({
      tag: 'g',
      attributes: { transform: 'translate(2 3)' },
      children: [
        { tag: 'path', attributes: { d: 'M0' }, children: [] },
        { tag: 'path', attributes: { d: 'M1' }, children: [] },
      ],
    })
  })

  it('leaves a place for a use that names a part that slots, with the place the art gives it', () => {
    const [tree] = expandUses(
      parseMarkup('<use transform="translate(2 3)" href="#eyes-1"/>'),
      defs,
      { slotOf: () => 'the-place' },
    )

    expect(tree).toEqual({
      tag: 'g',
      attributes: { id: 'the-place', 'data-place': 'translate(2 3)' },
      children: [],
    })
  })

  it('leaves no place inside a mask, for the part needs drawing there', () => {
    const maskDefs = new Map([['mouth', parseMarkup('<path d="M9"/>')]])
    const [tree] = expandUses(
      [element('mask', { id: 'beard' }, [element('use', { href: '#mouth' })])],
      maskDefs,
      { slotOf: () => 'the-place' },
    )

    expect(pickMarkup([tree ?? element('g')], (node) => node.tag === 'path')).toHaveLength(1)
    expect(
      pickMarkup([tree ?? element('g')], (node) => node.attributes.id === 'the-place'),
    ).toEqual([])
  })

  it('leaves out a use that names nothing known, or that holds itself', () => {
    expect(
      expandUses(parseMarkup('<use href="#no-such"/><g><use href="#eyes-1"/></g>'), defs),
    ).toEqual([
      {
        tag: 'g',
        attributes: {},
        children: [
          {
            tag: 'g',
            attributes: {},
            children: [
              { tag: 'path', attributes: { d: 'M0' }, children: [] },
              { tag: 'path', attributes: { d: 'M1' }, children: [] },
            ],
          },
        ],
      },
    ])

    const round = new Map<string, readonly MarkupNode[]>([
      ['round', [element('g', {}, [element('use', { href: '#round' })])]],
    ])
    expect(expandUses(parseMarkup('<use href="#round"/>'), round)).toEqual([
      { tag: 'g', attributes: {}, children: [{ tag: 'g', attributes: {}, children: [] }] },
    ])
  })
})

describe('ownMarkupIds', () => {
  it('makes the ids of the masks and clips its own, the references to them following', () => {
    const tree = parseMarkup(
      '<g mask="url(#m)"><mask id="m"><path d="M0"/></mask><clipPath id="c"><rect d="M1"/></clipPath></g>',
    )
    const [owned] = ownMarkupIds(tree, 'x')

    expect(owned?.attributes.mask).toBe('url(#m-x)')
    const ids = pickMarkup([owned ?? element('g')], (node) => node.attributes.id !== undefined).map(
      ({ attributes }) => attributes.id,
    )
    expect(ids).toEqual(['m-x', 'c-x'])
  })

  it('leaves a drawing without masks or clips as it is', () => {
    const tree = parseMarkup('<g><path d="M0"/></g>')

    expect(ownMarkupIds(tree, 'x')).toEqual(tree)
  })
})
