import { projectIds } from '@/mocks/shared/db'
import { apiEndpoints } from '@/shared/api/endpoints'
import { HttpMethod, HttpStatus } from '@/shared/api/http'
import { serverErrorOn } from '@/test/msw'
import type { SentRequestCase } from '@/test/suites'

import { listProjectTraceLinks } from '../trace-links.api'

export const projectId = projectIds.mentor

const linksPath = apiEndpoints.projectTraceLinks.path({ projectId })

/** A call of the trace links API, and the request it sends. */
export const sentRequestCases = [
  {
    name: 'lists a page of the links of a project',
    call: () => listProjectTraceLinks(projectId, null, 200),
    request: { method: 'GET', path: `${linksPath}?limit=200`, body: null },
  },
  {
    name: 'lists the next page of the links',
    call: () => listProjectTraceLinks(projectId, '2', 2),
    request: { method: 'GET', path: `${linksPath}?limit=2&cursor=2`, body: null },
  },
  {
    name: 'lists the links that match every filter',
    call: () =>
      listProjectTraceLinks(projectId, null, 50, {
        linkType: 'derived_from',
        sourceItemId: 'i1',
        targetItemId: 'i2',
      }),
    request: {
      method: 'GET',
      path: `${linksPath}?link_type=derived_from&source_item_id=i1&target_item_id=i2&limit=50`,
      body: null,
    },
  },
] satisfies SentRequestCase[]

/** A call, the handler that refuses it, and the error it throws. */
export const apiErrorCases = [
  {
    name: 'a failed read of the links',
    refuse: () => serverErrorOn(HttpMethod.Get, apiEndpoints.projectTraceLinks.pattern),
    call: () => listProjectTraceLinks(projectId, null, 200),
    error: {
      status: HttpStatus.InternalServerError,
      code: null,
      message: 'Failed to load the links (HTTP 500)',
    },
  },
]
