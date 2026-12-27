import { z } from 'zod'

import { itemRefSchema } from '@/modules/artifact/entities/@x/run'

import { runUsageSchema, stepNoteKinds } from '../runs/runs.types'

// Temporary hand-written schema for the steps of a run.
// TODO: replace with the types generated into src/shared/api/generated/ once they exist.

/** The statuses of a step of a run. */
export const runStepStatuses = ['running', 'waiting', 'succeeded', 'failed', 'skipped'] as const

export type RunStepStatus = (typeof runStepStatuses)[number]

/** A short note of a step to the user, in Markdown. */
export const stepNoteSchema = z.object({
  kind: z.enum(stepNoteKinds),
  /** The name of the tool, on a note of kind `tool`. */
  tool: z.string().nullish(),
  text: z.string(),
  created_at: z.iso.datetime(),
})

export type StepNote = z.infer<typeof stepNoteSchema>

/** Why a step ran. */
export const stepReasons = ['start', 'rework', 'message', 'review'] as const

/** What a note of an agent to the later steps says. */
export const agentNoteKinds = ['reason', 'left_undone', 'check_next'] as const

/** A note that the agent of a step wrote for the steps after it: a note, never a fact. */
export const agentNoteSchema = z.object({ kind: z.enum(agentNoteKinds), text: z.string() })

export type AgentNote = z.infer<typeof agentNoteSchema>

/** An item that a step wrote, by its key and its title when the step wrote it. */
export const recapItemSchema = z.object({ key: z.string(), title: z.string() })

/** What a step that succeeded did: why it ran, in which round, the directives it took in, the
 * items it wrote, and the notes its agent left for the steps after it. */
export const stepRecapSchema = z.object({
  reason: z.enum(stepReasons),
  iteration: z.number().int(),
  directive_ids: z.array(z.string()),
  created: z.array(recapItemSchema),
  /** The items whose lifecycle fields the step changed. */
  changed: z.array(recapItemSchema),
  superseded: z.array(recapItemSchema),
  links_added: z.number().int(),
  agent_notes: z.array(agentNoteSchema),
})

export type StepRecap = z.infer<typeof stepRecapSchema>

/** One step of a run: a node of the workflow that ran, with what it used and produced. */
export const runStepSchema = z.object({
  id: z.string(),
  run_id: z.string(),
  sequence: z.number().int(),
  node: z.string(),
  agent_role: z.string().nullable(),
  stage: z.string(),
  status: z.enum(runStepStatuses),
  iteration: z.number().int(),
  subject_item_id: z.string().nullable(),
  model_id: z.string().nullable(),
  llm_calls: z.number().int(),
  usage: runUsageSchema,
  produced: z.array(itemRefSchema),
  // A step of a backend that sends no notes has none.
  notes: z.array(stepNoteSchema).default([]),
  // None for a step that failed, was taken back, or kept no recap.
  recap: stepRecapSchema.nullable().default(null),
  error: z.string().nullable(),
  started_at: z.iso.datetime(),
  finished_at: z.iso.datetime().nullable(),
})

export type RunStep = z.infer<typeof runStepSchema>

/** One line of the steps of a run: a step, or steps on one subject that read as one. */
export type StepEntry =
  | { type: 'step'; step: RunStep }
  /** Consecutive steps on one subject, such as the turns of one interview. */
  | { type: 'group'; steps: RunStep[]; key: string }

/** What a node of the workflow graph is doing in a run; a node without a step is idle. */
export type NodeStatus = 'idle' | 'running' | 'waiting' | 'done' | 'failed'

export interface NodeProgress {
  status: NodeStatus
  /** Steps of this node in the run. */
  visits: number
  lastStepId: string | null
}

/** Where a run is in the graph of its workflow. */
export interface RunProgress {
  /** A node that is not in the map is idle. */
  nodes: Record<string, NodeProgress>
  /** The edge between the last two steps, null when they are of one node or there is one step. */
  lastEdge: { source: string; target: string } | null
}
