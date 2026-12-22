import { describe, expect, it } from 'vitest'

import { itSendsRequests, itThrowsApiErrors } from '@/test/suites'

import { listProjectTraceLinks } from '../trace-links.api'
import { apiErrorCases, projectId, sentRequestCases } from './trace-links.api.data'

describe('trace links api', () => {
  it('lists the links of a project narrowed by the type and the source', async () => {
    const all = await listProjectTraceLinks(projectId, null, 200)
    const derived = await listProjectTraceLinks(projectId, null, 200, { linkType: 'derived_from' })
    const sourceId = derived.items[0]?.source_item_id
    const ofSource = await listProjectTraceLinks(projectId, null, 200, { sourceItemId: sourceId })

    expect(derived.items.length).toBeGreaterThan(0)
    expect(derived.items.length).toBeLessThan(all.items.length)
    expect(derived.items.every(({ link_type }) => link_type === 'derived_from')).toBe(true)
    expect(ofSource.items.every(({ source_item_id }) => source_item_id === sourceId)).toBe(true)
  })

  itSendsRequests(sentRequestCases)

  itThrowsApiErrors(apiErrorCases)
})
