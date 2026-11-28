import type { MarkupNode } from '@/shared/lib/markup'

/** Every element of a markup drawing, at any depth, in the order they are drawn: a parent before its children. */
export function allNodesOf(nodes: readonly MarkupNode[]): MarkupNode[] {
  return nodes.flatMap((node) => [node, ...allNodesOf(node.children)])
}

/** The fill of every element of a markup drawing, at any depth; the elements that have none are left out. */
export function fillsOf(nodes: readonly MarkupNode[]): string[] {
  return allNodesOf(nodes).flatMap((node) =>
    node.attributes.fill === undefined ? [] : [node.attributes.fill],
  )
}

/** The elements of a markup drawing, at any depth, whose class is one of those given, taken whole. */
export function nodesWithClass(
  nodes: readonly MarkupNode[],
  ...classes: readonly string[]
): MarkupNode[] {
  return allNodesOf(nodes).filter((node) => classes.includes(node.attributes.class ?? ''))
}
