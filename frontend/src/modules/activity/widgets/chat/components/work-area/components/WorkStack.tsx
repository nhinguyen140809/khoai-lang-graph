'use client'

import type { Run } from '@/modules/run/entities'
import { FloatingStack } from '@/shared/components/ui/floating-surface'

import { useWorkMode } from '../hooks/useWorkMode'
import { workAreaMessages } from '../work-area.constants'
import { AgentRail } from './AgentRail'
import { RunStatusCard } from './RunStatusCard'

/**
 * The stack at the top left of the work area, under the bar of the desk: the status of the run
 * above, the rail of the agents of the workflow under it. The mode of the area says whether the
 * parts are held open, and each part takes the rest from there.
 */
export function WorkStack({ projectId, run }: { projectId: string; run: Run | null }) {
  const { isPlayground } = useWorkMode()

  return (
    <FloatingStack placement="top-left" offset="sm" gap="1" aria-label={workAreaMessages.stack}>
      <RunStatusCard run={run} projectId={projectId} isPinned={isPlayground} />
      <AgentRail run={run} projectId={projectId} isPinned={isPlayground} />
    </FloatingStack>
  )
}
