'use client'

import type { Run } from '@/modules/run/entities'
import { FloatingStack } from '@/shared/components/ui/floating-surface'

import { workAreaMessages } from '../work-area.constants'
import { AgentRail } from './AgentRail'
import { RunStatusCard } from './RunStatusCard'

/**
 * The stack at the top left of the work area, under the bar of the desk: the status of the run
 * above, the rail of the agents of the workflow under it. Each part is closed on its own and opens
 * on a pointer over it; the playground mode holds them open.
 */
export function WorkStack({ projectId, run }: { projectId: string; run: Run | null }) {
  return (
    <FloatingStack placement="top-left" offset="sm" gap="1" aria-label={workAreaMessages.stack}>
      <RunStatusCard run={run} projectId={projectId} />
      <AgentRail run={run} projectId={projectId} />
    </FloatingStack>
  )
}
