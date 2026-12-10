'use client'

import { Suspense } from 'react'

import { ChatBody } from './ChatBody'
import { type ChatLoad, ChatThread } from './ChatThread'
import { ActivityPrompt } from './prompt/ActivityPrompt'
import { ChatIsland, OpenWorkButton, PlaygroundLoading, useWorkMode, WorkArea } from './work-area'

/**
 * The chat of the activity of a project inside the work area: the messages in an island, which the
 * playground takes the place of, and the prompt floating at the foot with the review that waits or
 * the news of the run over it. The prompt holds the button that turns the area over, and the
 * settings of the run are in the bar of the desk (`ChatSettingsBarItem`). While the thread loads,
 * the lines of a loading chat show in the island, and a glint on the stage in the playground.
 * @view user
 */
export function UserActivityChat({ projectId }: { projectId: string }) {
  return (
    <ChatThread
      projectId={projectId}
      renderLoad={(load) => (
        <Suspense fallback={null}>
          <UserChatLoad {...load} />
        </Suspense>
      )}
    >
      {({ thread, run, review, isEmpty, body }) => (
        <WorkArea
          projectId={projectId}
          run={run}
          chat={{ state: body.state, retry: body.onRetry }}
          review={review}
          prompt={
            <ActivityPrompt
              projectId={projectId}
              thread={thread}
              run={run}
              shouldFocus={isEmpty}
              footerStart={<OpenWorkButton />}
            />
          }
        >
          {/* The prompt floats over the island, so the end of the chat leaves it room to be read;
              under a review the messages end above all that floats, and need none. */}
          <ChatBody
            {...body}
            contentClassName={review === null ? 'pb-(--work-prompt-room)' : 'pb-4'}
          />
        </WorkArea>
      )}
    </ChatThread>
  )
}

/**
 * What stands for the chat whose thread is not there: in the chat mode, in the island of the chat,
 * as its messages would, so that the playground stays behind it; in the playground, the glint of
 * the stage while it loads, and the failure over it.
 */
function UserChatLoad({ isError, content }: ChatLoad) {
  const { isPlayground } = useWorkMode()
  if (!isPlayground) {
    return (
      <ChatIsland>
        <div className="flex min-h-0 flex-1 flex-col pt-6">{content}</div>
      </ChatIsland>
    )
  }
  if (isError) return content

  return (
    <div className="relative isolate h-full">
      <PlaygroundLoading />
    </div>
  )
}
