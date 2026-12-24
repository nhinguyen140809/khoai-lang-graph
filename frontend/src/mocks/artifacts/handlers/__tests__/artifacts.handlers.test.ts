import { describe, expect, it } from 'vitest'

import type { Artifact, Revision } from '@/modules/artifact/entities'
import { apiEndpoints } from '@/shared/api/endpoints'
import { callApi, getApiItems, openPage } from '@/test/msw'
import { itRejectsRequests } from '@/test/suites'

import { projectIds } from '../../../shared/db'
import {
  analysis,
  artifactRejectedCases,
  readAnalysis,
  scenarioCases,
} from './artifacts.handlers.data'

const artifactPath = apiEndpoints.artifact.path({ artifactId: analysis.id })

describe('the artifact handlers', () => {
  itRejectsRequests(artifactRejectedCases)

  it.each(scenarioCases)('answer the scenario of $name', async ({ page, path, status }) => {
    openPage(page)

    expect((await callApi({ method: 'GET', path })).status).toBe(status)
  })

  it('lists no artifact in the empty scenario', async () => {
    openPage('/?mock-artifacts=empty')

    const artifacts = await getApiItems<Artifact>(
      apiEndpoints.projectArtifacts.path({ projectId: projectIds.mentor }),
    )

    expect(artifacts).toEqual([])
  })

  it('makes an old version current again as a new version', async () => {
    const restored = await callApi({
      method: 'POST',
      path: `${artifactPath}/restore`,
      body: { version: 2 },
      headers: readAnalysis,
    })

    expect(restored.body).toMatchObject({
      version: analysis.version + 1,
      content: {
        key_findings: [
          'Students want to see free hours before they book.',
          'The admin wants to approve mentors.',
        ],
        open_questions: ['How long is a session?'],
      },
    })
    const [latest] = await getApiItems<Revision>(`${artifactPath}/revisions`)
    expect(latest).toMatchObject({ change_reason: 'restored' })
  })
})
