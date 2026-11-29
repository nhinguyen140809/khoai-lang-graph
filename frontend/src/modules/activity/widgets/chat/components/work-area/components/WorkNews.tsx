'use client'

import { type ReactNode, useMemo } from 'react'

import type { Run } from '@/modules/run/entities'
import type { Message } from '@/modules/thread/entities'
import { CalloutSlot } from '@/shared/components/callout'
import { createCalloutStore, useCallout, useCalloutPublisher } from '@/shared/lib/callout'
import { readingMsOf } from '@/shared/lib/transient'

import { useLastAgentWord } from '../hooks/useLastAgentWord'
import { useWorkMode } from '../hooks/useWorkMode'
import { AgentWordCard } from './AgentWordCard'

/** The callouts of the news of the run: what the place over the prompt says. */
const newsCallouts = createCalloutStore()

interface WorkNewsProps {
  /** The run on screen, whose news the place says. */
  run: Run | null
  /** The review that waits for the user, which holds the place of the news while it waits. */
  review: ReactNode
}

/**
 * The news of the run, said into the callouts of the place over the prompt: the last word of an
 * agent, taken from the end of the messages the chat reads. The review that waits holds the place
 * while it does. The notes of the work are said by the agent on the stage of the playground.
 */
export function WorkNews({ run, review }: WorkNewsProps) {
  const { mode } = useWorkMode()
  const word = useLastAgentWord(run)
  // The callout the place says: a new one for each word, so that what it holds is fresh, and none
  // while no agent has spoken.
  const callout = useMemo(() => {
    if (word === undefined || word === null) return null
    return {
      id: word.id,
      readMs: readingMsOf(word.content),
      content: <NewsItem run={run} word={word} />,
    }
  }, [word, run])
  useCalloutPublisher(newsCallouts, callout)

  // The news shows in the playground alone, and the review that waits holds its place while it does.
  return (
    <CalloutSlot
      store={newsCallouts}
      holder={review}
      isLive={mode === 'playground'}
      className="pt-3"
    />
  )
}

/**
 * The island of the word that shows, held by the place that shows it, which hands what holds it
 * over the content itself.
 */
function NewsItem({ run, word }: { run: Run | null; word: Message }) {
  const callout = useCallout()

  return <AgentWordCard run={run} message={word} hold={callout?.hold} onEscape={callout?.dismiss} />
}
