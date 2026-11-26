'use client'

import { type Run, stageNowOf, type StageProgress, useStageProgress } from '@/modules/run/entities'
import {
  assistanceWorkflowRef,
  useWorkflowDefinition,
  type WorkflowDefinition,
} from '@/modules/workflow/entities'

import type { WorkAgent, WorkAgents } from '../work-area.types'

/** The agents of one workflow, from its definition: its agent nodes with the names of their roles and stages. */
function agentsOf(definition: WorkflowDefinition): WorkAgent[] {
  const stageTitles = new Map(definition.stages.map((stage) => [stage.key, stage.title]))
  return definition.nodes.flatMap((node) => {
    if (node.kind !== 'agent') return []
    const label = definition.agent_roles.find((entry) => entry.key === node.agent_role)?.label
    return [
      {
        role: node.agent_role,
        label: label ?? node.agent_role,
        stage: node.stage,
        stageTitle: stageTitles.get(node.stage) ?? node.stage,
      },
    ]
  })
}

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

/** The stages of the tree as a flat list of keys, in their order, parents before their children. */
function flatStageKeys(stages: readonly StageProgress[]): string[] {
  return stages.flatMap((stage) => [stage.key, ...flatStageKeys(stage.children)])
}

/**
 * The agent at work now, which the rail shows when it is closed: the agent of the stage the run is
 * at, or the one agent of the workflow when the run belongs to it. A review stage has no agent of
 * its own, so the agent of the stage before it, whose work is under review, stands in; without a
 * run, or before the stages load, the first agent of the requirements workflow, the one that takes
 * the request in.
 */
export function useCurrentWorkAgent(
  run: Run | null,
  projectId: string,
  agents: WorkAgents,
): WorkAgent | undefined {
  const progress = useStageProgress(run, projectId)
  const stages = progress.state === 'success' ? progress.stages : []
  const stage = stageNowOf(stages)

  if (run?.workflow_name === assistanceWorkflowRef.name) return agents.assistance[0]
  if (stage === undefined) return agents.main[0]
  // From the stage the run is at, back to the first one that an agent works in.
  const keys = flatStageKeys(stages)
  const place = keys.indexOf(stage.key)
  const agentBefore = keys
    .slice(0, place + 1)
    .toReversed()
    .map((key) => agents.main.find((agent) => agent.stage === key))
    .find((agent) => agent !== undefined)
  return agentBefore ?? agents.main[0]
}
