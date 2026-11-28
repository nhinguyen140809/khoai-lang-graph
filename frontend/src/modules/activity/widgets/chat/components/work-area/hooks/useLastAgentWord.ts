'use client'

import { useMemo } from 'react'

import { messagesByRun } from '@/modules/activity/entities'
import { type Run } from '@/modules/run/entities'
import { type Message, useThreadMessages } from '@/modules/thread/entities'

import { lastAgentWordOf } from '../work-area.utils'

/**
 * The last word of an agent in the run on screen: the same messages the chat reads, taken from
 * their end. The island above the prompt carries it while the chat is closed, and the chat holds
 * the whole of it. It is undefined while the messages load, and null when no agent has spoken. The
 * messages come a page at a time, the newest last, so they load until their last page is there.
 */
export function useLastAgentWord(run: Run | null): Message | null | undefined {
  const messages = useThreadMessages(run?.thread_id ?? '', { isEnabled: run !== null })
  // A page that failed to load leaves what there is to be said.
  const hasMoreToCome = messages.hasNextPage && !messages.isFetchNextPageError
  const isLoading = run !== null && (messages.isPending || hasMoreToCome)
  return useMemo(() => {
    if (isLoading) return undefined
    if (run === null) return null
    const ofRun = messagesByRun(messages.data?.pages.flatMap(({ items }) => items) ?? []).get(
      run.id,
    )
    return lastAgentWordOf(ofRun ?? [])
  }, [isLoading, messages.data, run])
}
