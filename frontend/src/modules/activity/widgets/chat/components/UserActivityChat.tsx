'use client'

import { ChatBody } from './ChatBody'
import { ChatThread } from './ChatThread'
import { ActivityPrompt } from './prompt/ActivityPrompt'
import { OpenWorkButton, WorkArea, WorkNews } from './work-area'

/**
 * The chat of the activity of a project inside the work area: the messages in an island, which the
 * playground takes the place of, and the prompt floating at the foot with the review that waits or
 * the news of the run over it. The prompt holds the button that turns the area over, and the
 * settings of the run are in the bar of the desk (`ChatSettingsBarItem`).
 * @view user
 */
export function UserActivityChat({ projectId }: { projectId: string }) {
  return (
    <ChatThread projectId={projectId}>
      {({ thread, run, review, isEmpty, body }) => (
        <WorkArea
          projectId={projectId}
          run={run}
          floating={
            <>
              {/* The review that waits and the news of the run share one place over the prompt:
                  whichever is newest shows in it, the older going out with a slide. */}
              <WorkNews run={run} review={review} />
              <ActivityPrompt
                projectId={projectId}
                thread={thread}
                run={run}
                shouldFocus={isEmpty}
                footerStart={<OpenWorkButton />}
              />
            </>
          }
        >
          {/* The prompt floats over the island, so the end of the chat leaves it room to be read. */}
          <ChatBody {...body} contentClassName="pb-28" />
        </WorkArea>
      )}
    </ChatThread>
  )
}
