'use client'

import { cn } from 'cn'
import { ActivityIcon } from 'lucide-react'
import type { ComponentProps, ReactNode } from 'react'

import { entryAnchorId } from '@/modules/activity/entities'
import type { Run } from '@/modules/run/entities'
import type { Message, Thread } from '@/modules/thread/entities'
import { EmptyState, ErrorState } from '@/shared/components/state'
import { Bubble, BubbleContent } from '@/shared/components/ui/bubble'
import { Message as MessageRow, MessageContent } from '@/shared/components/ui/message'
import {
  MessageScroller,
  MessageScrollerButton,
  MessageScrollerContent,
  MessageScrollerItem,
  MessageScrollerProvider,
  MessageScrollerViewport,
} from '@/shared/components/ui/message-scroller'
import { useScrollIntoViewById } from '@/shared/lib/viewport'

import { activityChatMessages, emptyMessages } from '../activity-chat.constants'
import type { ChatState, OlderRuns as OlderRunsLoad } from '../chat-state.types'
import { RunActivity } from './entries/RunActivity'
import { ChatLoading } from './states/ChatLoading'
import { LazyRun } from './states/LazyRun'
import { OlderRuns } from './states/OlderRuns'

export interface ChatBodyProps {
  state: ChatState
  runs: readonly Run[]
  byRun: ReadonlyMap<string | null, Message[]>
  olderRuns: OlderRunsLoad
  thread: Thread | null
  projectId: string
  targetEntryId: string | null
  scrollRef: ComponentProps<typeof MessageScrollerViewport>['ref']
  onRetry: () => void
  /** Extra classes of the content of the scroller, such as the room it leaves for a prompt that floats over it. */
  contentClassName?: string | undefined
}

/**
 * The body of the chat: its messages, and the way to the entry the address names, which is brought
 * into view whenever the body comes into the page.
 */
export function ChatBody(props: ChatBodyProps) {
  return (
    <>
      <ChatMessages {...props} />
      <TargetScroller target={props.targetEntryId} />
    </>
  )
}

/** What the chat shows in the place of its messages: the empty state, the load, its failure, or the runs one after another. */
function ChatMessages({
  state,
  runs,
  byRun,
  olderRuns,
  thread,
  projectId,
  targetEntryId,
  scrollRef,
  onRetry,
  contentClassName,
}: ChatBodyProps) {
  if (state === 'empty') {
    return (
      <ChatFill>
        <div className="flex flex-1 items-center justify-center">
          <EmptyState
            icon={ActivityIcon}
            title={activityChatMessages.emptyTitle}
            description={activityChatMessages.emptyDescription}
          />
        </div>
      </ChatFill>
    )
  }
  if (state === 'pending') {
    return (
      <ChatFill>
        <ChatLoading />
      </ChatFill>
    )
  }
  if (state === 'error') {
    return (
      <ChatFill>
        <ErrorState message={activityChatMessages.loadError} onRetry={onRetry} />
      </ChatFill>
    )
  }
  return (
    <MessageScrollerProvider autoScroll>
      <MessageScroller className="min-h-0 flex-1">
        <MessageScrollerViewport ref={scrollRef}>
          <MessageScrollerContent className={cn('mx-auto max-w-4xl px-6 pt-6', contentClassName)}>
            <OlderRuns olderRuns={olderRuns} firstRunId={runs[0]?.id ?? null} />
            {runs.map((run) => (
              <MessageScrollerItem
                key={run.id}
                scrollAnchor={run === runs.at(-1)}
                isLive={run === runs.at(-1)}
              >
                {/* A run far from the screen is drawn when the reader nears it, unless an entry of the chat is named by the address, which could be in any of them. */}
                <LazyRun isEager={run === runs.at(-1) || targetEntryId !== null}>
                  <RunActivity
                    run={run}
                    messages={byRun.get(run.id) ?? emptyMessages}
                    thread={thread}
                    projectId={projectId}
                    targetEntryId={targetEntryId}
                  />
                </LazyRun>
              </MessageScrollerItem>
            ))}
            {(byRun.get(null) ?? emptyMessages).map((message) => (
              <MessageScrollerItem key={message.id}>
                <UserMessageBubble message={message} />
              </MessageScrollerItem>
            ))}
          </MessageScrollerContent>
        </MessageScrollerViewport>
        <MessageScrollerButton />
      </MessageScroller>
    </MessageScrollerProvider>
  )
}

/**
 * What stands in the place of the messages: it takes all the height that they would, so that what
 * follows the body, such as the prompt, stays at the foot, and scrolls where that is too little.
 */
function ChatFill({ children }: { children: ReactNode }) {
  return (
    <div data-slot="chat-fill" className="flex min-h-0 flex-1 flex-col overflow-y-auto">
      {children}
    </div>
  )
}

/**
 * The bubble of a message of the user that no run has taken in yet, at the end of the chat: it is
 * always the newest message, since a run takes a message in as soon as it exists.
 */
function UserMessageBubble({ message }: { message: Message }) {
  return (
    <div id={entryAnchorId(message.id)} className="px-1 py-1.5">
      <MessageRow align="end">
        <MessageContent>
          <Bubble align="end" variant="tinted">
            <BubbleContent>
              <p className="whitespace-pre-wrap">{message.content}</p>
            </BubbleContent>
          </Bubble>
        </MessageContent>
      </MessageRow>
    </div>
  )
}

/** Scrolls the entry the address names into view once its run has loaded. */
function TargetScroller({ target }: { target: string | null }) {
  useScrollIntoViewById(target === null ? null : entryAnchorId(target), {
    block: 'center',
    focus: true,
  })
  return null
}
