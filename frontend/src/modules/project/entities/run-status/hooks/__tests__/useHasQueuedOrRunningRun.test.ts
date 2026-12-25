import { waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'

import { server } from '@/mocks/msw-server.setup'
import { projectIds } from '@/mocks/shared/db'
import { buildThread } from '@/mocks/threads/threads.fixtures'
import type { RunStatus } from '@/modules/run/entities/@x/project'
import { useProjectThreads } from '@/modules/thread/entities/@x/project'
import { apiEndpoints } from '@/shared/api/endpoints'
import { renderHookWithProviders } from '@/test/render'

import { useHasQueuedOrRunningRun } from '../useHasQueuedOrRunningRun'
import { twoThreads } from './useProjectRunResult.data'

const projectId = projectIds.mentor

// The threads of the project as the API answers them, read again on each request.
function answerThreads(threads: unknown[]) {
  server.use(
    http.get(apiEndpoints.projectThreads.pattern, () =>
      HttpResponse.json({ items: threads, next_cursor: null }),
    ),
  )
}

function threadWithLatestRun(latestRunStatus: RunStatus | null) {
  return buildThread({ id: 'only', project_id: projectId, latest_run_status: latestRunStatus })
}

describe('useHasQueuedOrRunningRun', () => {
  it('reads a run that works in a thread that the status does not show', async () => {
    // The thread that waits for a review needs the user most, so the status shows it; the other works.
    answerThreads(twoThreads)
    const { result } = renderHookWithProviders(() => useHasQueuedOrRunningRun(projectId))

    await waitFor(() => {
      expect(result.current).toBe(true)
    })
  })

  it('counts a queued run', async () => {
    answerThreads([threadWithLatestRun('queued')])
    const { result } = renderHookWithProviders(() => useHasQueuedOrRunningRun(projectId))

    await waitFor(() => {
      expect(result.current).toBe(true)
    })
  })

  it.each<RunStatus | null>(['interrupted', 'succeeded', 'failed', null])(
    'is false when the latest run of each thread is %s',
    async (status) => {
      answerThreads([threadWithLatestRun(status)])
      const { result } = renderHookWithProviders(() => ({
        hasQueuedOrRunningRun: useHasQueuedOrRunningRun(projectId),
        threads: useProjectThreads(projectId),
      }))

      // The answer stays false once the threads have loaded.
      await waitFor(() => {
        expect(result.current.threads.isSuccess).toBe(true)
      })
      expect(result.current.hasQueuedOrRunningRun).toBe(false)
    },
  )
})
