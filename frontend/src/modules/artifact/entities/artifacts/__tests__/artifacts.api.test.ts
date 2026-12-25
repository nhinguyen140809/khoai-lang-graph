import { describe, expect, it } from 'vitest'

import { projectIds } from '@/mocks/shared/db'
import { itSendsRequests, itThrowsApiErrors } from '@/test/suites'

import { getArtifact, listProjectArtifacts } from '../artifacts.api'
import { apiErrorCases, plan, sentRequestCases } from './artifacts.api.data'

describe('artifacts api', () => {
  it('lists the artifacts of a project in the order of the stages that make them', async () => {
    const artifacts = await listProjectArtifacts(projectIds.mentor)

    expect(artifacts.map(({ kind }) => kind).slice(0, 3)).toEqual([
      'elicitation_plan',
      'research_corpus',
      'persona_catalog',
    ])
  })

  it('lists only the artifacts that match the filters', async () => {
    const artifacts = await listProjectArtifacts(projectIds.mentor, {
      kind: 'requirement_specification',
    })

    expect(artifacts.map(({ kind }) => kind)).toEqual(['requirement_specification'])
  })

  it('reads an artifact as it was at an older version', async () => {
    const older = await getArtifact(plan.id, 1)

    expect(older).toMatchObject({ id: plan.id, version: 1 })
  })

  itSendsRequests(sentRequestCases)

  itThrowsApiErrors(apiErrorCases)
})
