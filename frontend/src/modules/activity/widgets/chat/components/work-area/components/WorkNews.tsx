'use client'

import { type ReactNode, useEffect, useMemo } from 'react'

import type { Run } from '@/modules/run/entities'
import { DirectionalSwap, swapMs, usePresence } from '@/shared/components/animation'
import {
  CalloutProvider,
  type CalloutStore,
  createCalloutStore,
  useCallout,
  useCalloutPublisher,
} from '@/shared/lib/callout'
import { readingMsOf, useTransientShow } from '@/shared/lib/transient'

import { useLastAgentWord } from '../hooks/useLastAgentWord'
import { useLatestStepNote } from '../hooks/useLatestStepNote'
import { useWorkMode } from '../hooks/useWorkMode'
import type { WorkNewsItem } from '../work-area.types'
import { newestNewsOf, newsKeyOf, newsTextOf } from '../work-area.utils'
import { AgentWordCard } from './AgentWordCard'
import { StepNoteCard } from './StepNoteCard'

/** The callouts of the news of the run: what the place over the prompt says. */
const newsCallouts = createCalloutStore()

interface WorkNewsProps {
  /** The run on screen, whose news the place says. */
  run: Run | null
  /** The review that waits for the user, which holds the place of the news while it waits. */
  review: ReactNode
}

/**
 * The news of the run, said into the callouts of the place over the prompt: the same messages and
 * steps the chat reads, taken from their end. What the place says is the newest of them, and the
 * review that waits holds the place while it does.
 */
export function WorkNews({ run, review }: WorkNewsProps) {
  const { mode } = useWorkMode()
  const word = useLastAgentWord(run)
  const note = useLatestStepNote(run)
  // The callout the place says: a new one whenever the news changes, so that what it holds is
  // fresh, and none while the run has said nothing. Nothing is the newest until both of what it
  // comes from are known: the one that loads first could be old news.
  const callout = useMemo(() => {
    const news = word === undefined || note === undefined ? null : newestNewsOf(word, note)
    if (news === null) return null
    return {
      id: newsKeyOf(news),
      readMs: readingMsOf(newsTextOf(news)),
      content: <NewsItem run={run} news={news} />,
    }
  }, [word, note, run])
  useCalloutPublisher(newsCallouts, callout)

  return <NewsSlot store={newsCallouts} review={review} isLive={mode === 'playground'} />
}

interface NewsSlotProps {
  store: CalloutStore
  review: ReactNode
  /** Whether the news shows: the playground alone, for the review holds the place while it waits. */
  isLive: boolean
}

/**
 * The one place over the prompt, where one thing shows at a time: the review that waits while one
 * does, else the callout said into the store, the last word of an agent or the latest note of
 * its work. What arrives shows and what showed before goes out with a slide, the newer passing
 * the older, the way the versions of a document pass one another; what was said while nothing
 * was live (the chat was open, or a review held the place) never says itself afterwards, and
 * neither does what the place saw before it was left and visited again. The news, but never the
 * review, stays only for as long as it reads, held by a pointer resting on it or a focus within
 * it; and while it is held, what arrives waits, for only the newest of what waited shows once
 * the hold lets go.
 */
export function NewsSlot({ store, review, isLive }: NewsSlotProps) {
  const callout = store((state) => state.callout)
  const hasSeen = store((state) => state.hasSeen)
  const markSeen = store((state) => state.markSeen)
  const show = useTransientShow<ReactNode>(isLive && review === null, callout, { hasSeen })
  // Whatever reaches the place is seen, whether it showed or the place was not live.
  const calloutId = callout?.id
  useEffect(() => {
    if (calloutId !== undefined) markSeen(calloutId)
  }, [calloutId, markSeen])
  const isNews = review === null && show.isShown && show.shown !== null
  const newsKey = isNews && show.shown !== null ? show.shown.id : null
  const key = review !== null ? 'review' : (newsKey ?? 'quiet')
  // The place stays in the page while its content goes out, and leaves when it has gone, so that
  // the prompt keeps its place when nothing is said.
  const isMounted = usePresence(key !== 'quiet', swapMs)
  if (!isMounted) return null

  return (
    // Going quiet, nothing new gives the box its size, so what leaves keeps it until it is gone:
    // taken out of the flow, it would be clipped away at once.
    <DirectionalSwap swapKey={key} mode={key === 'quiet' ? 'wait' : 'sync'} className="pt-3">
      {review !== null
        ? review
        : isNews && <CalloutProvider value={show}>{show.shown?.content}</CalloutProvider>}
    </DirectionalSwap>
  )
}

/**
 * The island of the piece of news that shows: the card of its kind, held by the place that shows
 * it, which hands what holds it over the content itself.
 */
function NewsItem({ run, news }: { run: Run | null; news: WorkNewsItem }) {
  const callout = useCallout()

  return news.kind === 'word' ? (
    <AgentWordCard
      run={run}
      message={news.message}
      hold={callout?.hold}
      onEscape={callout?.dismiss}
    />
  ) : (
    <StepNoteCard note={news.note} hold={callout?.hold} onEscape={callout?.dismiss} />
  )
}
