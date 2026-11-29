'use client'

import { type ReactNode, Suspense } from 'react'

import { useActivityThread } from '@/modules/activity/entities'
import type { Run } from '@/modules/run/entities'
import type { Thread } from '@/modules/thread/entities'
import { ErrorState } from '@/shared/components/state'
import { useKeptScroll } from '@/shared/lib/memory'
import { RouteParam, useRouteParam } from '@/shared/routes'

import { activityChatMessages } from '../activity-chat.constants'
import { useRegisterUiCommands } from '../hooks/useRegisterUiCommands'
import { useReviewFocus } from '../hooks/useReviewFocus'
import { useThreadChat } from '../hooks/useThreadChat'
import type { ChatBodyProps } from './ChatBody'
import { ChatLoading } from './states/ChatLoading'
import { PendingReview } from './states/PendingReview'

/** The parts of the chat of a thread, which the layout of a view places. */
export interface ChatParts {
  projectId: string
  thread: Thread | null
  /** The run on screen; none before the thread has one. */
  run: Run | null
  /** The review that waits for the user; null while none does. */
  review: ReactNode
  /** Whether the chat holds nothing yet. */
  isEmpty: boolean
  /** What the body of the chat shows (`ChatBody`). */
  body: Omit<ChatBodyProps, 'contentClassName'>
}

interface ChatThreadProps {
  projectId: string
  /** Lays the parts of the chat out, once the thread of the activity is there. */
  children: (parts: ChatParts) => ReactNode
  /** Places what stands for the chat while the thread loads, or says that it cannot; as it is by default. */
  renderLoad?: (load: ChatLoad) => ReactNode
}

/** What stands for a chat whose thread is not there: its loading lines, or the failure of its load. */
export interface ChatLoad {
  isError: boolean
  content: ReactNode
}

/**
 * The thread of the activity of a project with everything its chat shows: it loads the thread,
 * follows its runs and keeps the place of the scroll. It places nothing itself: the layout of a view does, from the parts it is given.
 */
export function ChatThread({
  projectId,
  children,
  renderLoad = ({ content }) => content,
}: ChatThreadProps) {
  const thread = useActivityThread(projectId)

  return (
    <div className="flex h-full min-h-0 flex-col">
      {thread.state === 'pending' && renderLoad({ isError: false, content: <ChatLoading /> })}
      {thread.state === 'error' &&
        renderLoad({
          isError: true,
          content: (
            <ErrorState
              message={activityChatMessages.loadError}
              onRetry={() => {
                thread.retry()
              }}
            />
          ),
        })}
      {thread.state === 'success' && (
        <Suspense fallback={null}>
          <LoadedThread projectId={projectId} thread={thread.thread}>
            {children}
          </LoadedThread>
        </Suspense>
      )}
    </div>
  )
}

/** The chat of a thread that is there: its runs with their entries, and the review that waits. */
function LoadedThread({
  projectId,
  thread,
  children,
}: ChatThreadProps & { thread: Thread | null }) {
  const { runs, byRun, runOnScreen, pendingReview, state, retry, olderRuns } = useThreadChat(
    thread?.id ?? null,
    thread !== null,
  )
  const keptScroll = useKeptScroll('chat', { from: 'end' })
  const { attach: attachReview, show: showReview, hasCard: hasReview } = useReviewFocus()
  useRegisterUiCommands({ thread, showReview, hasReview })
  const target = useRouteParam(RouteParam.Entry)

  // Each review has its own form: the answers of the question before it are not its own.
  const review =
    runOnScreen !== null && pendingReview !== null ? (
      <PendingReview
        key={pendingReview.id}
        ref={attachReview}
        interrupt={pendingReview}
        run={runOnScreen}
      />
    ) : null

  return children({
    projectId,
    thread,
    run: runOnScreen,
    review,
    isEmpty: state === 'empty',
    body: {
      state,
      runs,
      byRun,
      olderRuns,
      thread,
      projectId,
      targetEntryId: target,
      scrollRef: keptScroll,
      onRetry: retry,
    },
  })
}
