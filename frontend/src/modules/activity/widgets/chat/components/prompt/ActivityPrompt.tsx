'use client'

import { type ReactNode, useRef } from 'react'
import { toast } from 'sonner'

import { useWatchAnswer } from '@/modules/activity/features/answer-commands'
import {
  useChosenRunSettings,
  useClearChosenRunSettings,
} from '@/modules/activity/features/choose-run-settings'
import { isUnfinishedRunStatus, type Run } from '@/modules/run/entities'
import { StopRunButton } from '@/modules/run/features/stop'
import { AttachedSources, PickSourceItem, useUploadSources } from '@/modules/source/features/upload'
import type { Thread } from '@/modules/thread/entities'
import { useSendMessage } from '@/modules/thread/features/send-message'
import { dictationProblemMessage } from '@/shared/components/dictation'
import {
  PromptAddMenu,
  PromptAttachments,
  PromptBar,
  PromptBarEnd,
  PromptBox,
  PromptDictation,
  PromptDictationProvider,
  PromptFooter,
  PromptFooterEnd,
  PromptFooterStart,
  PromptInput,
  type PromptInputSize,
  PromptListeningGlow,
  PromptSend,
  PromptTextarea,
  usePromptDraft,
} from '@/shared/components/prompt'
import { hasText } from '@/shared/lib/guards'
import { useFocusWhen } from '@/shared/lib/viewport'

import { activityChatMessages } from '../../activity-chat.constants'

/** The prompt of the chat: it joins Send with the settings of the run the next message starts, and its plus uploads sources to the project. */
export function ActivityPrompt({
  projectId,
  thread,
  run,
  shouldFocus = false,
  size = 'slim',
  footerStart,
}: {
  projectId: string
  thread: Thread | null
  run: Run | null
  /** The empty state focuses the prompt, so that the first message can be typed at once. */
  shouldFocus?: boolean
  /** The box of the chat is slim, one row that grows with its send beside the text; a place can ask for another size. */
  size?: PromptInputSize
  /** What the layout of the view puts at the start of the row under the prompt. */
  footerStart?: ReactNode
}) {
  // The draft is kept for the chat of the project, so that it is there again when the page loads.
  const [text, setText] = usePromptDraft(`chat:${projectId}`)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  // The prompt takes the focus as the chat opens, so that the next message can be typed at once.
  useFocusWhen(inputRef, shouldFocus)
  const chosen = useChosenRunSettings(thread?.id ?? null)
  const clearChosen = useClearChosenRunSettings()
  const { send, isPending } = useSendMessage({ projectId, thread })
  const watchAnswer = useWatchAnswer()
  // Kept here, not in the menu, so that an upload goes on after the menu has closed.
  const upload = useUploadSources(projectId)
  const isBlank = !hasText(text)
  const isStoppable = run !== null && isUnfinishedRunStatus(run.status)

  return (
    <PromptInput
      size={size}
      label={activityChatMessages.prompt.label}
      value={text}
      onValueChange={setText}
      onSubmit={(content) => {
        send(content, {
          runConfig: chosen,
          onSent: (sent) => {
            // What the answer asks for is done when it arrives, by this page.
            watchAnswer(sent)
            setText('')
            if (thread !== null) clearChosen(thread.id)
            // A click on Send takes the focus to the button; it goes back to the box.
            inputRef.current?.focus()
          },
        })
      }}
      keysHint={activityChatMessages.prompt.keys}
      isPending={isPending}
      inputRef={inputRef}
    >
      <PromptDictationProvider
        onProblem={(problem) => {
          toast.error(dictationProblemMessage(problem))
        }}
      >
        <PromptBox behind={<PromptListeningGlow />}>
          {/* The files show while they go up, so that the wait has something to look at. */}
          <PromptAttachments isPresent={upload.isPending}>
            <AttachedSources files={upload.variables ?? []} state="uploading" />
          </PromptAttachments>
          <PromptTextarea placeholder={activityChatMessages.prompt.placeholder} />
          <PromptBar>
            <PromptBarEnd>
              {isBlank && isStoppable ? (
                <StopRunButton run={run} display="icon" />
              ) : (
                <PromptSend label={activityChatMessages.prompt.send} />
              )}
            </PromptBarEnd>
          </PromptBar>
        </PromptBox>
        <PromptFooter>
          <PromptFooterStart>{footerStart}</PromptFooterStart>
          <PromptFooterEnd>
            <PromptAddMenu>
              <PickSourceItem onPick={upload.mutate} />
            </PromptAddMenu>
            <PromptDictation />
          </PromptFooterEnd>
        </PromptFooter>
      </PromptDictationProvider>
    </PromptInput>
  )
}
