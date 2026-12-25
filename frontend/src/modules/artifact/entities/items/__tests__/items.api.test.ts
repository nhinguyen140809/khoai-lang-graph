import { describe, expect, it } from 'vitest'

import { HttpStatus } from '@/shared/api/http'
import { itSendsRequests, itThrowsApiErrors } from '@/test/suites'

import {
  deleteItem,
  getItem,
  listArtifactItems,
  listNestedArtifactItems,
  listProjectItems,
} from '../items.api'
import {
  analyzedRequirement,
  apiErrorCases,
  requirement,
  sentRequestCases,
  specification,
} from './items.api.data'

describe('items api', () => {
  it('lists the items of an artifact in outline order, with their depth', async () => {
    const page = await listArtifactItems(specification.id, null, 200)

    expect(page.items[0]).toMatchObject({ key: 'SEC-001', depth: 1, outline_number: '1' })
    expect(page.items.find(({ key }) => key === 'REQ-001')).toMatchObject({ depth: 3 })
    expect(page.next_cursor).toBeNull()
  })

  it('lists the items of an artifact with the items inside each one as its children', async () => {
    const page = await listNestedArtifactItems(specification.id, null, 200)

    const functional = page.items.find(({ key }) => key === 'SEC-003')
    const discovery = functional?.children.find(({ key }) => key === 'SEC-004')
    expect(discovery?.outline_number).toBe('3.1')
    expect(discovery?.children.map(({ key }) => key)).toEqual(['REQ-001', 'REQ-002'])
  })

  it('lists the next page of the items of an artifact', async () => {
    const first = await listArtifactItems(specification.id, null, 2)
    const second = await listArtifactItems(specification.id, first.next_cursor, 2)

    expect(first.items).toHaveLength(2)
    expect(second.items.map(({ id }) => id)).not.toContain(first.items[0]?.id)
  })

  it('lists the items of a project that match the filters', async () => {
    const page = await listProjectItems(requirement.project_id, null, 50, {
      kind: 'spec_requirement',
      text: 'req-001',
    })

    expect(page.items.map(({ key }) => key)).toEqual(['REQ-001'])
  })

  it('reads an item as it was at an older version', async () => {
    await deleteItem(analyzedRequirement.id, analyzedRequirement.version)

    const older = await getItem(analyzedRequirement.id, analyzedRequirement.version)

    expect(older.content.title).toBe(analyzedRequirement.content.title)
  })

  it('does not find a deleted item again', async () => {
    await deleteItem(analyzedRequirement.id, analyzedRequirement.version)

    await expect(getItem(analyzedRequirement.id)).rejects.toMatchObject({
      status: HttpStatus.NotFound,
    })
  })

  it('answers a version conflict for a deletion from a version the item no longer has', async () => {
    await expect(
      deleteItem(analyzedRequirement.id, analyzedRequirement.version - 1),
    ).rejects.toMatchObject({ status: HttpStatus.Conflict, code: 'version_conflict' })
  })

  itSendsRequests(sentRequestCases)

  itThrowsApiErrors(apiErrorCases)
})
