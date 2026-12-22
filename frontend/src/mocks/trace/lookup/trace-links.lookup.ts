import type { TraceLink } from '@/modules/trace/entities'

import { itemsWithDeleted } from '../../artifacts/artifacts.lookup'
import { traceLinkFixtures } from '../fixtures/trace-links.fixtures'

// The trace links as the mock server holds them: the fixtures, which no request changes.

/** Every current link. */
export function allTraceLinks(): TraceLink[] {
  return traceLinkFixtures
}

/**
 * The current links of a project: those that start at one of its items. A link to a deleted item
 * stays, since a deleted item stays readable.
 */
export function projectTraceLinks(projectId: string): TraceLink[] {
  const itemIds = new Set(
    itemsWithDeleted()
      .filter((item) => item.project_id === projectId)
      .map(({ id }) => id),
  )
  return allTraceLinks().filter(({ source_item_id }) => itemIds.has(source_item_id))
}
