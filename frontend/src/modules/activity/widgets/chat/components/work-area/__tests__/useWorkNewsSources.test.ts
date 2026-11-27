import { waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'

import { server } from '@/mocks/msw-server.setup'
import { buildRun } from '@/mocks/runs/fixtures/runs.fixtures'
import { projectIds, runIds, threadIds } from '@/mocks/shared/db'
import { apiEndpoints } from '@/shared/api/endpoints'
import { renderHookWithProviders } from '@/test/render'

import { useLastAgentWord } from '../hooks/useLastAgentWord'
import { useLatestStepNote } from '../hooks/useLatestStepNote'

/** The run that the fixtures hold words and steps of. */
const run = buildRun({
  id: runIds.mentorMain3,
  thread_id: threadIds.mentorMain,
  project_id: projectIds.mentor,
  number: 3,
})

describe.each([
  { name: 'useLastAgentWord', useSource: useLastAgentWord },
  { name: 'useLatestStepNote', useSource: useLatestStepNote },
])('$name', ({ useSource }) => {
  it('knows nothing while it loads, and then what the run has said', async () => {
    const { result } = renderHookWithProviders(() => useSource(run))

    expect(result.current).toBeUndefined()
    await waitFor(() => {
      expect(result.current).toBeTruthy()
    })
  })

  it('says there is nothing when there is no run', () => {
    const { result } = renderHookWithProviders(() => useSource(null))

    expect(result.current).toBeNull()
  })
})

describe('useLastAgentWord on a long thread', () => {
  it('says nothing is known while later pages of the messages are still to come', async () => {
    let isAsked = false
    server.use(
      http.get(apiEndpoints.threadMessages.pattern, () => {
        isAsked = true
        return HttpResponse.json({ items: [], next_cursor: 'page-2' })
      }),
    )
    const { result } = renderHookWithProviders(() => useLastAgentWord(run))

    await waitFor(() => {
      expect(isAsked).toBe(true)
    })
    await new Promise((resolve) => setTimeout(resolve, 20))

    expect(result.current).toBeUndefined()
  })
})
