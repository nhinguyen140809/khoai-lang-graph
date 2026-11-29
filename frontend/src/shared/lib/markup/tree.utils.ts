import type { ExpandUsesOptions, MarkupDefs, MarkupNode } from './markup.types'

/** An element of markup, with the attributes it takes and the elements it holds: the way to build a tree by hand, that the parser and the transforms also work on. */
export function element(
  tag: string,
  attributes: Readonly<Record<string, string>> = {},
  children: readonly MarkupNode[] = [],
): MarkupNode {
  return { tag, attributes, children }
}

const tagOf = /<(\/?)([a-zA-Z]+)((?:\s+[\w:-]+="[^"]*")*)\s*(\/?)>/g
const attributeOf = /([\w:-]+)="([^"]*)"/g

/** The attributes of one element, from the declarations of its tag, as they are written. */
function attributesOf(attributes: string): Record<string, string> {
  const parsed: Record<string, string> = {}
  for (const [, name = '', value = ''] of attributes.matchAll(attributeOf)) parsed[name] = value
  return parsed
}

/**
 * The elements that a markup string is, as a tree: tags with their attributes in double quotes,
 * the elements that open and close holding the ones between them. The markup holds only the tags
 * that a drawing draws with and their attributes in double quotes, so the parts of it that a
 * reader may not read, such as a script, have nowhere to go: a tag that is not closed, and any
 * text, are left out. This is the one place a markup string is read; everything else works on
 * the tree (see the transforms here, and `renderMarkup`).
 */
export function parseMarkup(markup: string): MarkupNode[] {
  const roots: MarkupNode[] = []
  const open: { tag: string; attributes: Record<string, string>; children: MarkupNode[] }[] = []
  const add = (node: MarkupNode) => (open.at(-1)?.children ?? roots).push(node)
  for (const [, closing, tag = '', attributes = '', selfClosing] of markup.matchAll(tagOf)) {
    if (closing === '/') {
      const done = open.pop()
      if (done !== undefined) add(element(done.tag, done.attributes, done.children))
      continue
    }
    if (selfClosing === '/') {
      add(element(tag, attributesOf(attributes)))
    } else open.push({ tag, attributes: attributesOf(attributes), children: [] })
  }
  return roots
}

/** The elements of a drawing, at any depth, that the function picks: a picked element is taken whole, its children unsearched. */
export function pickMarkup(
  nodes: readonly MarkupNode[],
  picks: (node: MarkupNode) => boolean,
): MarkupNode[] {
  return nodes.flatMap((node) => (picks(node) ? [node] : pickMarkup(node.children, picks)))
}

/** The drawing with the attributes of every element replaced by what the function gives for it, its children the same way: the transforms that only rename or repaint work through this. */
export function withAttributes(
  nodes: readonly MarkupNode[],
  of: (node: MarkupNode) => Readonly<Record<string, string>>,
): MarkupNode[] {
  return nodes.map((node) => ({
    ...node,
    attributes: of(node),
    children: withAttributes(node.children, of),
  }))
}

/** Whether a drawing has a mask in it, at any depth. */
function hasMaskIn(nodes: readonly MarkupNode[]): boolean {
  return nodes.some((node) => node.tag === 'mask' || hasMaskIn(node.children))
}

/**
 * The drawing with every `use` it holds standing for what it names: the elements of the group of
 * that id in the definitions, at the place that the transform gives it. A `use` whose id `slotOf`
 * answers with the id of a place leaves that place instead, to be filled when the drawing is
 * rendered - but never inside a mask, for a mask that cuts a part by the shape of it needs the
 * part drawn, not a place. A `use` that names nothing known, or that holds itself somewhere in
 * what it names, is left out.
 */
export function expandUses(
  nodes: readonly MarkupNode[],
  defs: MarkupDefs,
  options: ExpandUsesOptions = {},
): MarkupNode[] {
  const { slotOf, canSlot = true, seen = [] } = options
  return nodes.flatMap((node) => {
    if (node.tag !== 'use') {
      // Inside a mask nothing slots: a mask that cuts a part by the shape of it needs the part
      // drawn, not a place.
      const within = { ...options, canSlot: canSlot && node.tag !== 'mask' }
      return [{ ...node, children: expandUses(node.children, defs, within) }]
    }
    const id = node.attributes.href?.replace(/^#/, '') ?? ''
    const inner = defs.get(id)
    if (inner === undefined || seen.includes(id)) return []
    const slot = canSlot ? slotOf?.(id) : undefined
    if (slot !== undefined) {
      const place = node.attributes.transform
      return [element('g', { id: slot, ...(place === undefined ? {} : { 'data-place': place }) })]
    }
    const attributes =
      node.attributes.transform === undefined ? {} : { transform: node.attributes.transform }
    const within = { ...options, canSlot: canSlot && !hasMaskIn(inner), seen: [...seen, id] }
    return [element('g', attributes, expandUses(inner, defs, within))]
  })
}

/** The ids of the masks and the clips of a drawing, and the attributes that name them. */
const idAttributes = ['id'] as const
const referenceAttributes = ['mask', 'clip-path'] as const

/** The attributes of one element with the ids of a renaming: the id of a mask or a clip itself renamed, and the references to one (its `mask`, its `clip-path`) renamed with it. */
function renamedAttributes(
  attributes: Readonly<Record<string, string>>,
  renamed: ReadonlyMap<string, string>,
): Record<string, string> {
  const next: Record<string, string> = { ...attributes }
  for (const name of idAttributes) {
    const id = next[name]
    if (id !== undefined && renamed.has(id)) next[name] = renamed.get(id) ?? id
  }
  for (const name of referenceAttributes) {
    const reference = next[name]
    if (reference !== undefined) {
      next[name] = reference.replace(/url\(#([^)]+)\)/g, (_url, id: string) => {
        return `url(#${renamed.get(id) ?? id})`
      })
    }
  }
  return next
}

/**
 * The ids of the masks and of the clips of a drawing made its own, with every reference to them
 * the same, so that two drawings on a page, whose masks differ in what they cut, do not take
 * each other's: the id of each mask and clip gains the owner, and the attributes that refer to
 * one by `url(#...)` follow it.
 */
export function ownMarkupIds(nodes: readonly MarkupNode[], owner: string): MarkupNode[] {
  const renamed = new Map(
    pickMarkup(nodes, (node) => node.tag === 'mask' || node.tag === 'clipPath')
      .map((node) => node.attributes.id)
      .filter((id): id is string => id !== undefined)
      .map((id) => [id, `${id}-${owner}`] as const),
  )
  if (renamed.size === 0) return [...nodes]
  return withAttributes(nodes, ({ attributes }) => renamedAttributes(attributes, renamed))
}
