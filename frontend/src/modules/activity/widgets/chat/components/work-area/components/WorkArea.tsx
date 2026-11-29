'use client'

import { type ReactNode, useState } from 'react'

import type { Run } from '@/modules/run/entities'
import { Zoom } from '@/shared/components/animation'

import type { ChatState } from '../../../chat-state.types'
import { useStageLoad } from '../hooks/useStageLoad'
import { useWorkMode } from '../hooks/useWorkMode'
import { openWorkButtonId } from '../work-area.constants'
import { PlaygroundStage } from './PlaygroundStage'
import { WorkStack } from './WorkStack'

interface WorkAreaProps {
  projectId: string
  /** The run on screen, which the stack follows. */
  run: Run | null
  /** The load of the chat, and how to try it again. */
  chat: { state: ChatState; retry: () => void }
  /** The chat of the project, which the island holds while the area is in the chat mode. */
  children: ReactNode
  /** What floats at the bottom of the area, above the island it passes over: the prompt, and what waits above it. */
  floating?: ReactNode | undefined
}

/**
 * The working area of the chat of a project in the user view: the stage of the playground at the
 * back, which the agents work on; over it the island of the messages, which grows out of the button under the prompt when the chat opens and
 * goes back into it when the playground takes its place; the prompt that floats at the bottom of
 * the area, in the middle, with what waits above it; and the stack of the status of the run and
 * of the agents at the top left. The mode of the area lives in the query of the page
 * (`useWorkMode`), and the button under the prompt turns it over; the stack stays in both modes,
 * open of itself in the playground. What floats at the foot passes over the stage, which keeps its
 * place.
 * @view user
 */
export function WorkArea({ projectId, run, chat, floating, children }: WorkAreaProps) {
  const { isPlayground } = useWorkMode()
  const load = useStageLoad(run, projectId, chat)

  return (
    <div className="relative isolate flex h-full min-h-0 flex-col overflow-clip">
      <PlaygroundStage projectId={projectId} run={run} isCovered={!isPlayground} load={load} />
      <WorkStack projectId={projectId} run={run} isAgentKnown={load === 'ready'} />
      <ChatIsland>{children}</ChatIsland>
      {floating !== undefined && (
        // The strip that places the prompt spans the whole width, so that the prompt sits in the
        // middle of the area; it passes the pointer on outside the prompt, which takes it itself.
        <div className="pointer-events-none absolute inset-x-0 bottom-2 z-20">
          <div className="pointer-events-auto mx-auto flex w-full max-w-4xl flex-col gap-2 px-6">
            {floating}
          </div>
        </div>
      )}
    </div>
  )
}

/**
 * The messages of the chat in an island of their own, with room for the background of the app
 * around it. It opens out of the button under the prompt, the way a window of macOS opens out of
 * its icon in the dock, and goes back into it as the playground takes its place; the stage behind
 * it shows through its frost. It moves only once the mode has turned: an island that shows as the
 * page does, such as while the chat loads, is simply there.
 */
export function ChatIsland({ children }: { children: ReactNode }) {
  const { mode } = useWorkMode()
  const [firstMode] = useState(mode)
  const [hasTurned, setHasTurned] = useState(false)
  if (!hasTurned && mode !== firstMode) setHasTurned(true)

  return (
    <Zoom
      present={mode === 'chat'}
      // With no element to grow out of, it comes with no motion.
      originId={hasTurned ? openWorkButtonId : ''}
      className="flex min-h-0 flex-1 flex-col rounded-lg border border-foreground/10 surface-frost"
    >
      {children}
    </Zoom>
  )
}
