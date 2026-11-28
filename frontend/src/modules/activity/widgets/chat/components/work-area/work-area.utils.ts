import type { LatestStepNote } from '@/modules/activity/entities'
import type { Run, StageProgress } from '@/modules/run/entities'
import { type Message, messageAuthorLooks } from '@/modules/thread/entities'
import { assistanceWorkflowRef, type WorkflowDefinition } from '@/modules/workflow/entities'
import { queryStringOf } from '@/shared/lib/url'
import { RouteParam, type WorkMode } from '@/shared/routes'

import {
  railLeastRoom,
  railLeastScale,
  railPromptRoom,
  workAreaMessages,
} from './work-area.constants'
import type {
  AgentModelChoice,
  RailFit,
  WorkAgent,
  WorkAgents,
  WorkNewsItem,
} from './work-area.types'

/**
 * The address of the page with the work area in a mode: the query of the page keeps every other
 * parameter, such as the one that names what the reader beside the chat shows, and the parameter of
 * the mode is set for the playground or left out for the chat.
 */
export function workAddressOf(pathname: string, params: URLSearchParams, mode: WorkMode): string {
  const next = new URLSearchParams(params)
  if (mode === 'playground') next.set(RouteParam.Work, 'playground')
  else next.delete(RouteParam.Work)
  return `${pathname}${queryStringOf(next)}`
}

/**
 * The last word of an agent among the messages of a run, which the island above the prompt
 * carries; none before an agent has spoken.
 */
export function lastAgentWordOf(messages: readonly Message[]): Message | null {
  return messages.toReversed().find(({ author }) => messageAuthorLooks[author].isAgent) ?? null
}

/**
 * The newest of what the run has said, the last word of an agent or the latest note of its work,
 * whichever was said later: what the place over the prompt says; none before the run has said
 * anything.
 */
export function newestNewsOf(
  word: Message | null,
  note: LatestStepNote | null,
): WorkNewsItem | null {
  if (word === null) return note === null ? null : { kind: 'note', note }
  if (note === null) return { kind: 'word', message: word }
  return note.note.created_at > word.created_at
    ? { kind: 'note', note }
    : { kind: 'word', message: word }
}

/** The key of a piece of news: what it is, and which one it is. */
export function newsKeyOf(news: WorkNewsItem): string {
  return news.kind === 'word' ? `word:${news.message.id}` : `note:${news.note.note.created_at}`
}

/** The words of a piece of news, whose reading time they take. */
export function newsTextOf(news: WorkNewsItem): string {
  return news.kind === 'word' ? news.message.content : news.note.note.text
}

/** The agents of one workflow, from its definition: its agent nodes with the names of their roles and stages. */
export function agentsOf(definition: WorkflowDefinition): WorkAgent[] {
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

/** The stages of the tree as a flat list of keys, in their order, parents before their children. */
function flatStageKeys(stages: readonly StageProgress[]): string[] {
  return stages.flatMap((stage) => [stage.key, ...flatStageKeys(stage.children)])
}

/**
 * The agent at work in a run: the one of the assistance when the run belongs to it; else the agent
 * of the stage the run is at (`stageKey`), or of the nearest stage before it that has one, whose
 * work a stage without an agent, such as a review, is about; the first agent of the main workflow,
 * the one that takes the request in, before the stages are known.
 */
export function currentAgentOf({
  run,
  stages,
  stageKey,
  agents,
}: {
  run: Run | null
  stages: readonly StageProgress[]
  stageKey: string | undefined
  agents: WorkAgents
}): WorkAgent | undefined {
  if (run?.workflow_name === assistanceWorkflowRef.name) return agents.assistance[0]
  if (stageKey === undefined) return agents.main[0]
  const keys = flatStageKeys(stages)
  const agentBefore = keys
    .slice(0, keys.indexOf(stageKey) + 1)
    .toReversed()
    .map((key) => agents.main.find((agent) => agent.stage === key))
    .find((agent) => agent !== undefined)
  return agentBefore ?? agents.main[0]
}

/**
 * The place of an element in the page, whatever the scrolling of the area that holds it: the sum
 * of its offsets through the ancestors that place it.
 */
export function topOfPage(element: HTMLElement): number {
  let top = 0
  let node: Element | null = element
  while (node instanceof HTMLElement) {
    top += node.offsetTop
    node = node.offsetParent
  }
  return top
}

/**
 * How the rail of the agents fits between its top and the prompt at the foot of the window: whole
 * while it fits, shrunk to what fits down to its least share, and past that at the least share
 * with the height it may take before it scrolls (`maxLength`, in the pixels of the rail itself,
 * before it is shrunk).
 */
export function railFitOf({
  viewportHeight,
  top,
  length,
}: {
  viewportHeight: number
  top: number
  length: number
}): RailFit {
  if (length <= 0) return { scale: 1, maxLength: null }
  const room = Math.max(viewportHeight - top - railPromptRoom, railLeastRoom)
  const scale = Math.min(1, Math.max(room / length, railLeastScale))
  return { scale, maxLength: length * scale > room ? room / scale : null }
}

/** What the entry of the model of an agent says beside its name: the choice, or why there is none to say. */
export function modelSummaryOf(model: AgentModelChoice): string {
  if (model.state === 'pending') return workAreaMessages.modelsLoading
  if (model.state === 'error') return workAreaMessages.modelsUnavailable
  return model.chosenName ?? workAreaMessages.serverDefault
}
