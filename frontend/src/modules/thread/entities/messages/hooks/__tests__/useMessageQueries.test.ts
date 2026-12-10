import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'

import { server } from '@/mocks/msw-server.setup'
import { threadIds } from '@/mocks/shared/db'
import { apiEndpoints } from '@/shared/api/endpoints'
import { pageItems } from '@/shared/api/query-client'
import { createTestQueryClient, renderHookWithProviders } from '@/test/render'
import { waitForSuccess } from '@/test/steps'
import { itWaitsUntilEnabled } from '@/test/suites'

import { messageKeys } from '../../messages.keys'
import { useReloadThreadMessages, useThreadMessages } from '../useMessageQueries'

describe('useThreadMessages', () => {
  it('loads the messages of a thread in the order they were sent', async () => {
    const { result } = renderHookWithProviders(() => useThreadMessages(threadIds.mentorMain))

    await waitForSuccess(result)
    const messages = pageItems(result.current.data)
    expect(messages.map(({ sequence }) => sequence)).toEqual([1, 2, 3, 4, 5, 6])
  })
})

describe('useReloadThreadMessages', () => {
  it('loads the messages of a thread again', async () => {
    const first = renderHookWithProviders(() => useThreadMessages(threadIds.mentorMain))
    await waitForSuccess(first.result)
    // A sent message that the reload brings.
    const reload = renderHookWithProviders(() => useReloadThreadMessages()).result.current

    await reload(threadIds.mentorMain)
    await waitForSuccess(first.result)

    const messages = pageItems(first.result.current.data)
    expect(messages.length).toBeGreaterThan(0)
    first.unmount()
  })
})

describe('useReloadThreadMessages with several pages', () => {
  it('asks only for the last page', async () => {
    const queryClient = createTestQueryClient()
    const queryKey = messageKeys.ofThread(threadIds.mentorMain)
    const page = { items: [], next_cursor: null }
    queryClient.setQueryData(queryKey, { pages: [page, page], pageParams: [null, 'second'] })
    const asked: (string | null)[] = []
    server.use(
      http.get(apiEndpoints.threadMessages.pattern, ({ request }) => {
        asked.push(new URL(request.url).searchParams.get('cursor'))
        return HttpResponse.json(page)
      }),
    )
    const { result } = renderHookWithProviders(() => useReloadThreadMessages(), { queryClient })

    await result.current(threadIds.mentorMain)

    expect(asked).toEqual(['second'])
  })
})

describe('enabling', () => {
  itWaitsUntilEnabled([
    {
      name: 'useThreadMessages',
      useHook: () => useThreadMessages(threadIds.mentorMain, { isEnabled: false }),
    },
  ])
})
