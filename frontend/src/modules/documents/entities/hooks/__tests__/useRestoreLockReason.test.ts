import { waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { projectIds } from '@/mocks/shared/db'
import { recordChangeMessages } from '@/modules/artifact/entities'
import { openPage } from '@/test/msw'
import { renderHookWithProviders } from '@/test/render'

import { useRestoreLockReason } from '../useRestoreLockReason'

const projectId = projectIds.mentor

describe('useRestoreLockReason', () => {
  it.each(['waiting', 'done', 'failed'])('gives no reason while the run is %s', async (status) => {
    openPage(`/?mock-run-status=${status}`)
    const { result } = renderHookWithProviders(() => useRestoreLockReason(projectId))

    await waitFor(() => {
      expect(result.current).toBeNull()
    })
  })

  it('gives the reason while the run works', async () => {
    openPage('/?mock-run-status=running')
    const { result } = renderHookWithProviders(() => useRestoreLockReason(projectId))

    await waitFor(() => {
      expect(result.current).toBe(recordChangeMessages.locked)
    })
  })
})
