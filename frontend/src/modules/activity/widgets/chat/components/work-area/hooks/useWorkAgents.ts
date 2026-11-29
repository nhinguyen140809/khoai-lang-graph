import { type Run, stageNowOf, useRunLastWork, useStageProgress } from '@/modules/run/entities'
import { assistanceWorkflowRef, useWorkflowDefinition } from '@/modules/workflow/entities'

import type { WorkAgent, WorkAgents } from '../work-area.types'
import { agentsOf, currentAgentOf } from '../work-area.utils'

/**
 * The agents of the two workflows of the project, each one item of the rail of the work area: the
 * requirements workflow first, the one that answers a message about the app after. Each list is
 * empty while its definition loads.
 */
export function useWorkAgents(): WorkAgents {
  const main = useWorkflowDefinition()
  const assistance = useWorkflowDefinition(assistanceWorkflowRef)

  return {
    main: main.data !== undefined ? agentsOf(main.data) : [],
    assistance: assistance.data !== undefined ? agentsOf(assistance.data) : [],
  }
}

/** The agent at work now, which the rail marks (`currentAgentOf`); none while the agents load. */
export function useCurrentWorkAgent(
  run: Run | null,
  projectId: string,
  agents: WorkAgents,
): WorkAgent | undefined {
  const progress = useStageProgress(run, projectId)
  const stages = progress.state === 'success' ? progress.stages : []
  const work = useRunLastWork(run)
  // A phase on a subject, such as an interview, goes back and forth between its agents, so the
  // agent of the stage stands for it.
  const isWorking = work?.status === 'running' && work.subjectItemId === null

  return currentAgentOf({
    run,
    stages,
    stageKey: stageNowOf(stages)?.key,
    agents,
    workingRole: isWorking ? (work.steps.at(-1)?.agent_role ?? undefined) : undefined,
  })
}
