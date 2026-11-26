'use client'

import { type ReactNode } from 'react'

import type { Run } from '@/modules/run/entities'
import { DockZoom } from '@/shared/components/animation'

import { useWorkMode } from '../hooks/useWorkMode'
import { openWorkButtonId } from '../work-area.constants'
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
 * island of the messages, which grows out of the button under the prompt when the chat opens and
 * goes back into it when the playground takes its place; the prompt that floats at the bottom of
 * the area, in the middle, with what waits above it; and the stack of the status of the run and
 * of the agents at the top left. The mode of the area lives in the query of the page
 * (`useWorkMode`), and the button under the prompt turns it over; the stack stays in both modes,
 * open of itself in the playground, on the background of the app itself.
 * @view user
 */
export function WorkArea({ projectId, run, floating, children }: WorkAreaProps) {
  return (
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
  )
}

/**
 * The messages of the chat in an island of their own, with room for the background of the app
 * around it. It opens out of the button under the prompt, the way a window of macOS opens out of
 * its icon in the dock, and goes back into it as the playground takes its place; the playground
 * itself needs no island, for it sits on the background of the app directly.
 */
function ChatIsland({ children }: { children: ReactNode }) {
  const { mode } = useWorkMode()

  return (
    <DockZoom
      present={mode === 'chat'}
      originId={openWorkButtonId}
      className="m-2 flex min-h-0 flex-1 flex-col rounded-lg border border-foreground/10 surface-frost"
    >
      {children}
    </DockZoom>
  )
}
