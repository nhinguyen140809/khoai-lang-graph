import {
  contentFields,
  type ContentSchema,
  isNavigable,
  type IssueKind,
  itemTitle,
} from '@/modules/workflow/entities/@x/artifact'
import { groupBy } from '@/shared/lib/collections'
import { isEmpty } from '@/shared/lib/guards'

import { type Artifact, reviewStatus } from '../artifacts/artifacts.types'
import type { ArtifactItem, OutlineItem } from '../items/items.types'
import type { StatusCount } from '../status/item-status.types'
import { itemStatus, mergeStatusCounts } from '../status/item-status.utils'
import { itemNodeId } from './item-anchor.utils'
import type { ArrangedPlace, ArrangeInput, OutlineNode } from './outline.types'
import { isBranch } from './outline-path.utils'

// The order of a document: sections nest by `parent_item_id`; under a parent, the items that are not
// sections form runs of one kind, in the order of the item kinds of the artifact kind. An item may
// hold items of its own kind, as an epic holds stories: they follow it in its run. The outline of
// the side panel and the parts of the page of a document both read this order from `arrangeItems`.

/** What the arrangement knows of the items: which are sections, and which sit under another item. */
interface Placing {
  isSection: (item: OutlineItem) => boolean
  /** The id of the item of its own kind that holds the item; null for one that no item holds. */
  holderOf: (item: OutlineItem) => string | null
}

function placingOf(input: ArrangeInput): Placing {
  const byId = new Map(input.items.map((item) => [item.id, item]))
  const isSection = (item: OutlineItem) => input.kinds.get(item.kind)?.display === 'heading'
  const holderOf = (item: OutlineItem) => {
    const parent = item.parent_item_id === null ? undefined : byId.get(item.parent_item_id)
    return parent !== undefined && !isSection(parent) && parent.kind === item.kind
      ? parent.id
      : null
  }
  return { isSection, holderOf }
}

/** An item and what it holds, each followed by what it holds in turn, in the order given. */
function withHeld(item: OutlineItem, input: ArrangeInput, placing: Placing): OutlineItem[] {
  const held = input.items.filter((candidate) => placing.holderOf(candidate) === item.id)
  return [item, ...held.flatMap((below) => withHeld(below, input, placing))]
}

function placeUnder(
  parentId: string | null,
  input: ArrangeInput,
  placing: Placing,
  sectionIds: ReadonlySet<string>,
): ArrangedPlace {
  const { isSection, holderOf } = placing
  // An item sits in the section that is its parent. One that no section and no item holds sits at
  // the top, so that none is ever left out.
  const inside = input.items.filter((item) => {
    if (holderOf(item) !== null) return false
    return parentId === null
      ? item.parent_item_id === null || !sectionIds.has(item.parent_item_id)
      : item.parent_item_id === parentId
  })
  const rank = (kind: string) => {
    const index = input.itemKinds.indexOf(kind)
    return index === -1 ? input.itemKinds.length : index
  }
  const runs = groupBy(
    inside.filter((item) => !isSection(item)),
    ({ kind }) => kind,
  )
    .map(({ key, items }) => ({
      kind: key,
      items: items.flatMap((item) => withHeld(item, input, placing)),
    }))
    .toSorted((a, b) => rank(a.kind) - rank(b.kind))
  return {
    sections: inside
      .filter(isSection)
      .map((item) => ({ item, place: placeUnder(item.id, input, placing, sectionIds) })),
    runs,
  }
}

/** The items of an artifact in the order of its document (see the top of this file). */
export function arrangeItems(input: ArrangeInput): ArrangedPlace {
  const placing = placingOf(input)
  const sections = input.items.filter(placing.isSection).map(({ id }) => id)
  return placeUnder(null, input, placing, new Set(sections))
}

/**
 * The items of one document as its outline reads them: without the superseded, each with the
 * depth of its place. A read of the items of one artifact already comes with the depth, so this
 * serves the reads of a whole project, which have no place of their own.
 */
export function outlineItemsOf(items: readonly ArtifactItem[]): OutlineItem[] {
  const own = items.filter(({ review_status }) => review_status !== reviewStatus.superseded)
  return own.map((item) => ({ ...item, depth: depthOf(item, own) }))
}

/** The depth of an item in its outline: 1 at the top, one more under each parent. */
function depthOf(item: ArtifactItem, own: readonly ArtifactItem[]): number {
  const parent = own.find(({ id }) => id === item.parent_item_id)
  return parent === undefined ? 1 : depthOf(parent, own) + 1
}

function countOf(place: ArrangedPlace): number {
  return (
    place.runs.reduce((total, { items }) => total + items.length, 0) +
    place.sections.reduce((total, { place: inner }) => total + countOf(inner), 0)
  )
}

interface OutlineContext extends ArrangeInput {
  issueKinds: readonly IssueKind[]
  /** The items made from an older version of an item they link to; empty by default. */
  outOfDateIds: ReadonlySet<string>
}

function runNodes(place: ArrangedPlace, context: OutlineContext, parentId: string): OutlineNode[] {
  return place.runs.flatMap(({ kind, items }) => {
    const view = context.kinds.get(kind)
    if (view !== undefined && !isNavigable(view.schema)) return []
    const inRun = new Set(items.map(({ id }) => id))
    const nodeOf = (item: OutlineItem): OutlineNode => {
      const status = itemStatus(item, context.issueKinds, { outOfDateIds: context.outOfDateIds })
      const row = {
        type: 'item' as const,
        id: itemNodeId(item.id),
        item,
        title: itemTitle(view?.schema, item),
        status,
      }
      const nodes = items.filter(({ parent_item_id }) => parent_item_id === item.id).map(nodeOf)
      if (nodes.length === 0) return row
      const statusCounts = mergeStatusCounts([[{ status, count: 1 }], statusCountsOf(nodes)])
      return { ...row, under: { nodes, statusCounts } }
    }
    const children = items
      .filter(({ parent_item_id }) => parent_item_id === null || !inRun.has(parent_item_id))
      .map(nodeOf)
    return [
      {
        type: 'group',
        id: `group:${parentId}:${kind}`,
        kind,
        title: view?.title ?? kind,
        count: items.length,
        statusCounts: statusCountsOf(children),
        children,
      },
    ]
  })
}

/** The statuses of the items under the rows given, the ones in the sections and groups included. */
function statusCountsOf(nodes: readonly OutlineNode[]): StatusCount[] {
  return mergeStatusCounts(
    nodes.map((node) => {
      if (node.type === 'item') {
        return node.under?.statusCounts ?? [{ status: node.status, count: 1 }]
      }
      return isBranch(node) ? node.statusCounts : []
    }),
  )
}

function placeNodes(
  place: ArrangedPlace,
  context: OutlineContext,
  parentId: string,
): OutlineNode[] {
  const sections: OutlineNode[] = place.sections.map(({ item, place: inner }) => {
    const children = placeNodes(inner, context, item.id)
    return {
      type: 'section',
      id: `section:${item.id}`,
      item,
      title: itemTitle(context.kinds.get(item.kind)?.schema, item),
      count: countOf(inner),
      statusCounts: statusCountsOf(children),
      children,
    }
  })
  return [...sections, ...runNodes(place, context, parentId)]
}

/**
 * The outline of an artifact, in the order of the document. An artifact without items gives one row
 * for each filled field of its content. A section or a group counts the statuses of the rows under
 * it; how much they ask of the user depends on the review, so the reader decides it.
 */
export function artifactOutline(
  input: ArrangeInput & {
    artifact: Pick<Artifact, 'id' | 'content'>
    artifactSchema: ContentSchema | undefined
    issueKinds: readonly IssueKind[]
    /** The items made from an older version of an item they link to; empty by default. */
    outOfDateIds?: ReadonlySet<string>
  },
): OutlineNode[] {
  if (input.items.length === 0) {
    if (input.artifactSchema === undefined) return []
    return contentFields(input.artifactSchema)
      .filter(({ name }) => !isEmpty(input.artifact.content[name]))
      .map(({ name, title }) => ({ type: 'field', id: `field:${name}`, name, title }))
  }
  return placeNodes(
    arrangeItems(input),
    { ...input, outOfDateIds: input.outOfDateIds ?? new Set() },
    'root',
  )
}
