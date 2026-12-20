import { afterEach, describe, expect, it, vi } from 'vitest'

import { workflowRefFixture } from '@/mocks/workflow/workflow.fixtures'
import { renderHookWithProviders } from '@/test/render'
import { waitForSuccess } from '@/test/steps'

import { assistanceWorkflowRef } from '../../../workflow-ref/workflow-ref.constants'
import { workflowDefinitionStaleTime } from '../../stale-time.constants'
import { useWorkflowDefinition } from '../useWorkflowDefinition'

describe('useWorkflowDefinition', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('reads the current definition of a named workflow again once it is old', async () => {
    const { result, rerender } = renderHookWithProviders(() =>
      useWorkflowDefinition(assistanceWorkflowRef),
    )

    await waitForSuccess(result)
    expect(result.current.data?.name).toBe(assistanceWorkflowRef.name)
    expect(result.current.isStale).toBe(false)

    vi.setSystemTime(Date.now() + workflowDefinitionStaleTime)
    rerender()
    expect(result.current.isStale).toBe(true)
  })

  it('loads the current definition', async () => {
    const { result } = renderHookWithProviders(() => useWorkflowDefinition())

    await waitForSuccess(result)
    expect(result.current.data?.version).toBe(workflowRefFixture.version)
  })

  it('loads the definition at a version', async () => {
    const { result } = renderHookWithProviders(() => useWorkflowDefinition(workflowRefFixture))

    await waitForSuccess(result)
    expect(result.current.data?.stages.length).toBeGreaterThan(0)
  })
})
