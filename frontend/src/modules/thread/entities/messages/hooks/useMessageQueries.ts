import { type InfiniteData, useInfiniteQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'

import { type LiveRunQueryOptions, refetchIntervalOf } from '@/modules/run/entities/@x/thread'
import { cursorPagesOptions } from '@/shared/api/query-client'
import type { ListPage } from '@/shared/api/request'

import { listThreadMessages } from '../messages.api'
import { messagesFullReloadMs, messagesPageSize } from '../messages.constants'
import { messageKeys } from '../messages.keys'
import type { Message } from '../messages.types'

type MessagePages = InfiniteData<ListPage<Message>, string | null>

/**
 * Loads the latest messages of a thread again: the last page that is loaded, since new messages
 * are added at the end. A thread with at most one page loads as a whole.
 */
export function useReloadThreadMessages(): (threadId: string) => Promise<void> {
  const queryClient = useQueryClient()
  return async (threadId) => {
    const queryKey = messageKeys.ofThread(threadId)
    const loadAll = () => queryClient.invalidateQueries({ queryKey })
    const loaded = queryClient.getQueryData<MessagePages>(queryKey)
    if (loaded === undefined || loaded.pages.length < 2) {
      await loadAll()
      return
    }
    const cursor = loaded.pageParams.at(-1) ?? null
    try {
      const latest = await listThreadMessages(threadId, cursor, messagesPageSize)
      queryClient.setQueryData<MessagePages>(queryKey, (current) =>
        current === undefined
          ? current
          : {
              ...current,
              pages: current.pages.map((page, index) =>
                current.pageParams[index] === cursor ? latest : page,
              ),
            },
      )
    } catch {
      // The query itself loads again, so that a failure shows as the state of the query.
      await loadAll()
    }
  }
}

/**
 * The messages of a thread, in the order they were sent, a page at a time. While the run works,
 * every page is read again now and then, and once more when the run ends, since the agents also
 * take in messages that are not on the last page.
 */
export function useThreadMessages(
  threadId: string,
  { isEnabled = true, runStatus }: LiveRunQueryOptions = {},
) {
  const queryClient = useQueryClient()
  const isRunWorking = refetchIntervalOf(runStatus) !== false
  const wasRunWorking = useRef(isRunWorking)
  useEffect(() => {
    if (wasRunWorking.current && !isRunWorking) {
      void queryClient.invalidateQueries({ queryKey: messageKeys.ofThread(threadId) })
    }
    wasRunWorking.current = isRunWorking
  }, [isRunWorking, queryClient, threadId])

  return useInfiniteQuery({
    queryKey: messageKeys.ofThread(threadId),
    queryFn: ({ pageParam }) => listThreadMessages(threadId, pageParam, messagesPageSize),
    ...cursorPagesOptions,
    refetchInterval: isRunWorking ? messagesFullReloadMs : false,
    enabled: isEnabled,
  })
}
