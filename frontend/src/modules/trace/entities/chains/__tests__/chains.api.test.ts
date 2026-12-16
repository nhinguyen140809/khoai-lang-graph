import { describe, expect, it } from 'vitest'

import { itemFixtureByKey } from '@/mocks/artifacts/fixtures/artifacts.fixtures'
import { projectIds } from '@/mocks/shared/db'
import { itSendsRequests } from '@/test/suites'

import { getArtifactTrace, getItemTrace } from '../chains.api'
import { requirement, sentRequestCases, specification } from './chains.api.data'

/** The keys of the items of a trace, in the order the API lists them. */
function keysOf(trace: { items: { key: string }[] }): string[] {
  return trace.items.map(({ key }) => key)
}

describe('traces api', () => {
  it('reads the chain of an item down to the interview and up to the backlog', async () => {
    const trace = await getItemTrace(requirement.id)

    expect(keysOf(trace)).toEqual([
      'AR-001',
      'OBS-001',
      'OBS-002',
      'PER-001',
      'PER-001#2',
      'RAW-001',
      'REQ-001',
      'SRC-001',
      'US-001',
    ])
    expect(trace.links).toHaveLength(9)
  })

  it('reads what the item was built from going backward, and what was built from it going forward', async () => {
    const backward = await getItemTrace(requirement.id, { direction: 'backward' })
    const forward = await getItemTrace(requirement.id, { direction: 'forward' })

    expect(keysOf(backward)).toEqual([
      'AR-001',
      'OBS-001',
      'OBS-002',
      'PER-001',
      'PER-001#2',
      'RAW-001',
      'REQ-001',
      'SRC-001',
    ])
    expect(keysOf(forward)).toEqual(['REQ-001', 'US-001'])
  })

  it('says the epic of a story, and no link for it', async () => {
    const story = itemFixtureByKey(projectIds.mentor, 'US-001')
    const epic = itemFixtureByKey(projectIds.mentor, 'EP-001')

    const trace = await getItemTrace(story.id, { direction: 'both', depth: 1 })

    expect(trace.parts).toEqual([{ part_item_id: story.id, whole_item_id: epic.id }])
    expect(keysOf(trace)).toContain('EP-001')
    expect(trace.links.flatMap((link) => [link.source_item_id, link.target_item_id])).not.toContain(
      epic.id,
    )
  })

  it('stops a chain at the depth that is asked for', async () => {
    const trace = await getItemTrace(requirement.id, { direction: 'backward', depth: 1 })

    expect(keysOf(trace)).toEqual(['AR-001', 'REQ-001'])
    expect(trace.links).toHaveLength(1)
  })

  it('reads the chains of all the items of an artifact in one answer', async () => {
    const trace = await getArtifactTrace(specification.id)

    const ids = new Set(trace.items.map(({ id }) => id))
    expect(keysOf(trace)).toEqual(
      expect.arrayContaining(['REQ-001', 'US-001', 'AR-001', 'RAW-001', 'PER-001#2']),
    )
    expect(ids.size).toBe(trace.items.length)
    expect(
      trace.links.every((link) => ids.has(link.source_item_id) && ids.has(link.target_item_id)),
    ).toBe(true)
  })

  itSendsRequests(sentRequestCases)
})
