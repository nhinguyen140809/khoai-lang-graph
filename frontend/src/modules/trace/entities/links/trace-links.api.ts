import { apiEndpoints } from '@/shared/api/endpoints'
import { fetchPage, type ListPage } from '@/shared/api/request'
import { pathWithQuery } from '@/shared/lib/url'

import { type TraceLink, type TraceLinkFilters, traceLinkSchema } from './trace-links.types'

// TODO: switch to the generated client in src/shared/api/generated/ once it is generated.

/** One page of the current links of a project, without the removed ones. */
export function listProjectTraceLinks(
  projectId: string,
  cursor: string | null,
  limit: number,
  filters: TraceLinkFilters = {},
): Promise<ListPage<TraceLink>> {
  const path = pathWithQuery(apiEndpoints.projectTraceLinks.path({ projectId }), {
    link_type: filters.linkType,
    source_item_id: filters.sourceItemId,
    target_item_id: filters.targetItemId,
  })
  return fetchPage(path, traceLinkSchema, { limit, cursor, action: 'load the links' })
}
