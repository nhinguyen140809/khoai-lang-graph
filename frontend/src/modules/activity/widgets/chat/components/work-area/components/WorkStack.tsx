'use client'

import type { Run } from '@/modules/run/entities'
import { Presence } from '@/shared/components/animation'
import { useDeskRailInset } from '@/shared/components/frame'
import { FloatingStack } from '@/shared/components/ui/floating-surface'

import { useWorkAreaLayout } from '../hooks/useWorkAreaLayout'
import { workAreaMessages } from '../work-area.constants'
import { AgentRail } from './AgentRail'
import { RunStatusCard } from './RunStatusCard'

/**
 * The stack at the top left of the work area, under the bar of the desk: the status of the run
 * above, the rail of the agents of the workflow under it. The layout of the area tells it where
 * to sit, which the rail of the tools at the other edge is told too, and whether there is room
 * for it: with room the card is held open and the rail shows; without it the card is closed, which
 * a pointer or a focus opens, and the rail is gone. It slides between its forms as the layout
 * turns, without mounting again.
 */
export function WorkStack({ projectId, run }: { projectId: string; run: Run | null }) {
  const { offset, hasRoom } = useWorkAreaLayout()
  useDeskRailInset(offset)

  return (
    <FloatingStack
      placement="top-left"
      offset={offset}
      gap="2"
      aria-label={workAreaMessages.stack}
      className="transition-all duration-200 ease-out motion-reduce:transition-none"
    >
      <RunStatusCard run={run} projectId={projectId} isPinned={hasRoom} />
      <Presence present={hasRoom}>
        <AgentRail run={run} projectId={projectId} />
      </Presence>
    </FloatingStack>
  )
}
