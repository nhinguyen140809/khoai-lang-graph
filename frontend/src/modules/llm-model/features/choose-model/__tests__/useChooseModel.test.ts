import { act, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { server } from '@/mocks/msw-server.setup'
import { useModelSettings } from '@/modules/llm-model/entities'
import { apiEndpoints } from '@/shared/api/endpoints'
import { HttpMethod } from '@/shared/api/http'
import { recordRequests, serverErrorOn } from '@/test/msw'
import { renderHookWithProviders } from '@/test/render'
import { spyOnToast } from '@/test/steps'

import { useChooseModel } from '../useChooseModel'

/** The roles of each save that was sent, in the order of the saves. */
const savedRoles = (requests: ReturnType<typeof recordRequests>) =>
  requests
    .filter(({ method }) => method === HttpMethod.Put)
    .map(({ body }) =>
      (body as { items: { agent_role: string }[] }).items.map(({ agent_role }) => agent_role),
    )

describe('useChooseModel', () => {
  it('keeps the settings of the other roles when it saves before they are loaded', async () => {
    const requests = recordRequests()
    const { result } = renderHookWithProviders(() => useChooseModel())

    await act(() =>
      result.current.mutateAsync({ role: 'planner', modelId: 'anthropic:claude-opus-5' }),
    )

    await waitFor(() => {
      expect(savedRoles(requests)).toEqual([['analyst', 'persona_agent', 'planner']])
    })
  })

  it('keeps every choice made in a row, each save built on the one before it', async () => {
    const requests = recordRequests()
    const { result } = renderHookWithProviders(() => ({
      settings: useModelSettings(),
      choose: useChooseModel(),
    }))
    await waitFor(() => {
      expect(result.current.settings.isSuccess).toBe(true)
    })

    await act(() =>
      Promise.all([
        result.current.choose.mutateAsync({ role: 'planner', modelId: 'anthropic:claude-opus-5' }),
        result.current.choose.mutateAsync({
          role: 'interviewer',
          modelId: 'anthropic:claude-opus-5',
        }),
      ]),
    )

    await waitFor(() => {
      expect(savedRoles(requests).at(-1)).toEqual([
        'analyst',
        'persona_agent',
        'planner',
        'interviewer',
      ])
    })
  })

  it('saves nothing and says why when the settings cannot be loaded', async () => {
    const failed = spyOnToast('error')
    server.use(serverErrorOn(HttpMethod.Get, apiEndpoints.modelSettings.path()))
    const requests = recordRequests()
    const { result } = renderHookWithProviders(() => useChooseModel())

    act(() => {
      result.current.mutate({ role: 'planner', modelId: 'anthropic:claude-opus-5' })
    })

    await waitFor(() => {
      expect(failed).toHaveBeenCalled()
    })
    expect(savedRoles(requests)).toEqual([])
  })
})
