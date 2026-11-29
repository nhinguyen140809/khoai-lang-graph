'use client'

import { cn } from 'cn'
import type { ComponentProps } from 'react'

import { ChooseRunSettingsButton } from '@/modules/activity/features/choose-run-settings'

import { ChatBody } from './ChatBody'
import { ChatThread } from './ChatThread'
import { ActivityPrompt } from './prompt/ActivityPrompt'

/** The column of the chat: wide enough to read in comfort, with room at its sides. */
function ChatColumn({ className, ...props }: ComponentProps<'div'>) {
  return <div className={cn('mx-auto w-full max-w-4xl px-6', className)} {...props} />
}

/**
 * The chat of the activity of a project: its runs one after another, the review that waits under
 * them and the prompt at the foot, with the settings of the run the next message starts, its
 * progress being in the panel beside. It knows no frame: the page that places it says what opening
 * a document or an item does.
 * @view developer
 */
export function ActivityChat({ projectId }: { projectId: string }) {
  return (
    <ChatThread projectId={projectId}>
      {({ thread, run, review, isEmpty, body }) => (
        <>
          <ChatBody {...body} />
          {/* The review leaves the chat a share of the height, and scrolls inside what is left. */}
          {review !== null && (
            <ChatColumn className="flex max-h-3/5 min-h-0 flex-col pt-4">{review}</ChatColumn>
          )}
          <ChatColumn className={cn('pb-1', review === null ? 'pt-4' : 'pt-2')}>
            <ActivityPrompt
              projectId={projectId}
              thread={thread}
              run={run}
              shouldFocus={isEmpty}
              footerStart={<ChooseRunSettingsButton thread={thread} />}
            />
          </ChatColumn>
        </>
      )}
    </ChatThread>
  )
}
