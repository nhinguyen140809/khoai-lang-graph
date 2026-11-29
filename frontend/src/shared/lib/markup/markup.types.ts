import type { ReactNode } from 'react'

/** One element of a markup drawing: its tag, its attributes as they are written, and the elements it holds. Text has no place in it, for a markup drawing holds none. */
export interface MarkupNode {
  tag: string
  attributes: Readonly<Record<string, string>>
  children: readonly MarkupNode[]
}

/** The elements that the definitions of a drawing hold by the id of their group: what a `use` of that id stands for (see `expandUses`). */
export type MarkupDefs = ReadonlyMap<string, readonly MarkupNode[]>

/** What fills a place of a drawing when it is rendered: the place that the art gives the part, if it gives it one. */
export type SlotFiller = (place: string | undefined) => ReactNode

/** How the `use` elements of a drawing are expanded (see `expandUses`): which of them leave a place instead (`slotOf`), whether they may at all (`canSlot`, so that the masks of the definitions keep their parts drawn), and which are already being expanded (`seen`, so that one that holds itself stops). */
export interface ExpandUsesOptions {
  slotOf?: ((id: string) => string | undefined) | undefined
  canSlot?: boolean
  seen?: readonly string[] | undefined
}
