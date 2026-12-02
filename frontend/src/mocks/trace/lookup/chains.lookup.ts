import type { ArtifactItem } from '@/modules/artifact/entities'
import type { Trace, TraceDirection, TraceItem, TraceLink } from '@/modules/trace/entities'
import { distancesFrom, successorsFrom } from '@/shared/lib/graph'

import { itemsWithDeleted } from '../../artifacts/artifacts.lookup'
import { allTraceLinks } from './trace-links.lookup'

// The chains of the trace links, followed from some items.

// The id of the item of its own kind that holds an item, as an epic holds a story; a section only
// orders a document, so it is no such item.
function wholeOf(item: ArtifactItem, byId: ReadonlyMap<string, ArtifactItem>): string | null {
  const parent = item.parent_item_id === null ? undefined : byId.get(item.parent_item_id)
  if (parent === undefined || item.kind === 'section') return null
  return parent.kind === item.kind ? parent.id : null
}

// The parts that a trace says: a start brings the item that holds it going backward, and the items
// it holds going forward; every pair with both ends among the items of the trace is listed.
function partsOf(startIds: readonly string[], direction: TraceDirection, reached: Set<string>) {
  const all = itemsWithDeleted()
  const byId = new Map(all.map((item) => [item.id, item]))
  const starts = new Set(startIds)
  const itemIds = new Set(reached)
  for (const item of all) {
    const whole = wholeOf(item, byId)
    if (whole === null) continue
    if (direction !== 'forward' && starts.has(item.id)) itemIds.add(whole)
    if (direction !== 'backward' && starts.has(whole)) itemIds.add(item.id)
  }
  const parts = all.flatMap((item) => {
    const whole = wholeOf(item, byId)
    return whole !== null && itemIds.has(item.id) && itemIds.has(whole)
      ? [{ part_item_id: item.id, whole_item_id: whole }]
      : []
  })
  return { itemIds, parts }
}

/** One way to follow a link: from the item at one end of it to the item at the other end. */
interface LinkWay {
  leavesFrom: (link: TraceLink) => string
  leadsTo: (link: TraceLink) => string
}

// A link points from the later item to the earlier one: going backward follows it, going forward
// goes against it.
const backward: LinkWay = {
  leavesFrom: (link) => link.source_item_id,
  leadsTo: (link) => link.target_item_id,
}
const forward: LinkWay = {
  leavesFrom: (link) => link.target_item_id,
  leadsTo: (link) => link.source_item_id,
}
const waysOf: Record<TraceDirection, LinkWay[]> = {
  backward: [backward],
  forward: [forward],
  both: [backward, forward],
}

// The items and the links that following the links one way from the start items reaches, to
// `depth` links away, or as far as the links lead when `depth` is null.
function followWay(startIds: readonly string[], way: LinkWay, depth: number | null) {
  const links = allTraceLinks()
  const distances = distancesFrom(
    startIds,
    successorsFrom(links, way.leavesFrom, way.leadsTo),
    depth,
  )
  const followedLinks = links.filter((link) => {
    const distance = distances.get(way.leavesFrom(link))
    return distance !== undefined && (depth === null || distance < depth)
  })
  return { itemIds: [...distances.keys()], links: followedLinks }
}

function toTraceItem(item: ArtifactItem): TraceItem {
  const { id, artifact_id, key, kind, version, review_status, content } = item
  return { id, artifact_id, key, kind, version, review_status, content }
}

/**
 * The items that a trace from `startIds` reaches, with the start items, and the links it follows;
 * the items are in key order and the links in id order. `depth` is how many links away it goes, or
 * null for no limit.
 */
export function traceFrom(
  startIds: readonly string[],
  direction: TraceDirection,
  depth: number | null,
): Trace {
  const followed = waysOf[direction].map((way) => followWay(startIds, way, depth))
  const reached = new Set(followed.flatMap((one) => one.itemIds))
  const { itemIds, parts } = partsOf(startIds, direction, reached)
  const linksById = new Map(
    followed.flatMap((one) => one.links.map((link) => [link.id, link] as const)),
  )
  return {
    items: itemsWithDeleted()
      .filter(({ id }) => itemIds.has(id))
      .map(toTraceItem)
      .toSorted((a, b) => a.key.localeCompare(b.key)),
    links: [...linksById.values()].toSorted((a, b) => a.id.localeCompare(b.id)),
    parts,
  }
}
