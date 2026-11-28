import { createElement, type ReactNode } from 'react'

import type { MarkupNode, SlotFiller } from './markup.types'

/** The style of an element as React takes it, an object of properties in camel case, from the declarations of the attribute. */
function styleOf(declarations: string): Record<string, string> {
  return Object.fromEntries(
    declarations
      .split(';')
      .map((declaration) => declaration.split(':').map((part) => part.trim()))
      .filter(([name, value]) => name !== '' && value !== undefined)
      .map(([name = '', value = '']) => [propOf(name), value]),
  )
}

/** The name that React gives an attribute of the markup: `class` is `className`, and a name with a dash is in camel case (`clip-path` is `clipPath`). */
function propOf(name: string): string {
  if (name === 'class') return 'className'
  if (name.startsWith('data-') || name.startsWith('aria-') || name.includes(':')) return name
  return name.replace(/-([a-z])/g, (_dash, letter: string) => letter.toUpperCase())
}

/**
 * The elements of the page that a markup drawing is: each element of the tree a React element,
 * its attributes in the names that React takes, the style of it an object, and every element
 * keyed by its place in the tree. The places of the drawing - the empty elements whose id names
 * one in `slots` - are filled by what they are given, with the place that the art gives the part.
 */
export function renderMarkup(
  nodes: readonly MarkupNode[],
  slots: Readonly<Record<string, SlotFiller>> = {},
): ReactNode[] {
  let key = 0
  const render = (node: MarkupNode): ReactNode => {
    const props: Record<string, unknown> = { key: String(key++) }
    for (const [name, value] of Object.entries(node.attributes)) {
      props[propOf(name)] = name === 'style' ? styleOf(value) : value
    }
    const id = node.attributes.id
    const filler = id === undefined ? undefined : slots[id]
    if (filler !== undefined && node.children.length === 0) {
      return createElement(node.tag, props, filler(node.attributes['data-place']))
    }
    return createElement(node.tag, props, ...node.children.map(render))
  }
  return nodes.map(render)
}
