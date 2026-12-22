import type { ArtifactItem } from '@/modules/artifact/entities'
import type { ChangedTarget, ItemSummary, TraceLink } from '@/modules/trace/entities'

/** A link as the fixtures write it: the keys of its two items, which the builder turns into ids. */
export interface LinkSpec {
  source: string
  target: string
  type: string
  /** The version of the target when the link was made; the current one when absent. */
  targetVersion?: number
  targetQuote?: string
  sourceQuote?: string
  note?: string
}

/** The items of a project and the links between them, read from either end of a link. */
export interface ProjectLinks {
  items: ArtifactItem[]
  itemById: Map<string, ArtifactItem>
  links: TraceLink[]
  /** The items that an item links to with a link type. */
  targetsOf: (item: ArtifactItem, linkType: string) => ArtifactItem[]
  /** The items that link to an item with a link type. */
  sourcesOf: (item: ArtifactItem, linkType: string) => ArtifactItem[]
}

/** A row of the matrix: the items of the chain in the cells of their columns. */
export type MatrixCells = Record<string, ItemSummary[]>

/** A kind of gap in the links of a project: what it is called, and how to find the items in it. */
export interface GapRule {
  key: string
  title: string
  description: string
  itemsIn: (project: ProjectLinks) => ArtifactItem[]
  /** What the answer carries for each item: the targets that changed under its links, if the gap is about them. */
  changedTargetsOf?: (item: ArtifactItem, project: ProjectLinks) => ChangedTarget[]
}
