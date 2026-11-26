'use client'

import { type ReactNode, useMemo, useState } from 'react'

import type { Run } from '@/modules/run/entities'
import { Reveal } from '@/shared/components/animation'

import { useWorkMode, type WorkMode, WorkModeContext } from '../hooks/useWorkMode'
import { WorkStack } from './WorkStack'

interface WorkAreaProps {
  projectId: string
  /** The run on screen, which the stack follows. */
  run: Run | null
  /** The chat of the project, which the island holds while the area is in the chat mode. */
  children: ReactNode
  /** What floats at the bottom of the area, above the island it passes over: the prompt, and what waits above it. */
  floating?: ReactNode | undefined
}

/**
 * The working area of the chat of a project in the user view, over the background of the app: the
 * island of the messages, which tucks away in the playground mode; the prompt that floats at the
 * bottom of the area, in the middle, with what waits above it; and the stack of the status of the
 * run and of the agents at the top left. The area has two modes, chat and playground, kept by
 * `useWorkMode` and chosen by the button under the prompt; the stack stays in both, open of itself
 * in the playground.
 * @view user
 */
export function WorkArea({ projectId, run, floating, children }: WorkAreaProps) {
  // The area keeps its own mode, which does not outlive the page: the stack and the island read
  // it, and the button under the prompt turns it over.
  const [mode, setMode] = useState<WorkMode>('chat')
  const workMode = useMemo(
    () => ({
      mode,
      toggle: () => {
        setMode(mode === 'chat' ? 'playground' : 'chat')
      },
    }),
    [mode],
  )

  return (
    <WorkModeContext value={workMode}>
      <div className="relative flex h-full min-h-0 flex-col">
        <WorkStack projectId={projectId} run={run} />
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
    </WorkModeContext>
  )
}

/**
 * The messages of the chat in an island of their own, with room for the background of the app
 * around it. It leaves the area while the playground is open, and comes back over the work of the
 * area as the user comes back to the chat.
 */
function ChatIsland({ children }: { children: ReactNode }) {
  const { mode } = useWorkMode()
  if (mode !== 'chat') return null

  return (
    <Reveal className="m-2 flex min-h-0 flex-1 flex-col rounded-lg border border-foreground/10 surface-frost">
      {children}
    </Reveal>
  )
}
