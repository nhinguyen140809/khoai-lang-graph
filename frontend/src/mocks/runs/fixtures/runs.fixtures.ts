import type { Run, RunStep } from '@/modules/run/entities'

import { itemFixtures } from '../../artifacts/fixtures/artifacts.fixtures'
import { IdPrefix, isoTime, mockId, projectIds, runIds, threadIds, userId } from '../../shared/db'
import type { MockRunStatus } from '../../shared/scenario'
import { workflowRefFixture } from '../../workflow/workflow.fixtures'

// Mock runs and run steps. The third run of the main thread of the mentor platform is the run of
// the API examples: it retries the second run from its planner step and waits at the analysis
// review. Its status follows the `mock-run-status` scenario.

const SONNET = 'anthropic:claude-sonnet-5'
const MINI = 'openai:gpt-4.1-mini'

// The id of a step: the number of its run, then its sequence in the run.
export const buildStepId = (runIndex: number, sequence: number) =>
  mockId(IdPrefix.Step, runIndex * 1000 + sequence)

/** The id of the item of a project with this key, or the fallback for a key the mock data lacks. */
function itemIdOf(projectId: string, key: string, fallback = mockId(IdPrefix.Item, 0)): string {
  return (
    itemFixtures.find((item) => item.project_id === projectId && item.key === key)?.id ?? fallback
  )
}

/** The settings that the server gives a run when no level sets them. */
export const defaultRunConfigFixture: Run['run_config'] = {
  models: {
    intent_router: MINI,
    planner: SONNET,
    persona_generator: SONNET,
    interviewer: MINI,
    persona_agent: MINI,
    analyst: SONNET,
    requirement_engineer: SONNET,
    backlog_manager: SONNET,
    validator: SONNET,
  },
  review_checkpoints: ['checkpoint_personas', 'checkpoint_analysis', 'checkpoint_spec'],
  output_language: 'en',
  max_steps: 80,
  max_cost_usd: 2.0,
  parameters: { target_personas_num: 3, max_personas: 3, max_turns: 12, max_iterations: 2 },
}

/** The usage of a run that has not called a model yet. */
export const noUsage: Run['usage'] = {
  input_tokens: 0,
  output_tokens: 0,
  cache_read_tokens: 0,
  cache_write_tokens: 0,
  cost_usd: 0,
  duration_ms: 0,
}

function usage(costUsd: number, durationMs: number, inputTokens: number): Run['usage'] {
  return {
    input_tokens: inputTokens,
    output_tokens: Math.round(inputTokens / 5),
    cache_read_tokens: Math.round(inputTokens * 0.6),
    cache_write_tokens: 0,
    cost_usd: costUsd,
    duration_ms: durationMs,
  }
}

function run(fields: Partial<Run> & Pick<Run, 'id' | 'thread_id' | 'project_id' | 'number'>): Run {
  return {
    started_by: userId,
    workflow_name: 'requirements_engineering',
    workflow_version: workflowRefFixture.version,
    status: 'succeeded',
    current_stage: 'done',
    iteration_count: 0,
    run_config: defaultRunConfigFixture,
    retry_of_run_id: null,
    error: null,
    usage: usage(0.61, 412_000, 52_000),
    step_count: 71,
    last_event_id: 268,
    started_at: '2026-10-01T09:00:00Z',
    finished_at: '2026-10-01T09:12:00Z',
    ...fields,
  }
}

const finishedRuns: Run[] = [
  run({
    id: runIds.mentorMain1,
    thread_id: threadIds.mentorMain,
    project_id: projectIds.mentor,
    number: 1,
    started_at: '2026-10-02T08:10:01Z',
    finished_at: '2026-10-02T08:52:40Z',
  }),
  run({
    id: runIds.mentorMain2,
    thread_id: threadIds.mentorMain,
    project_id: projectIds.mentor,
    number: 2,
    step_count: 68,
    last_event_id: 262,
    status: 'failed',
    current_stage: 'specification',
    error: {
      code: 'cost_limit_exceeded',
      message: 'The next model call would exceed the cost limit of the run.',
      stage: 'specification',
    },
    usage: usage(1.98, 380_000, 140_000),
    started_at: '2026-10-04T10:00:00Z',
    finished_at: '2026-10-04T10:21:15Z',
  }),
  run({
    id: runIds.campusMain1,
    number: 1,
    thread_id: threadIds.campusMain,
    project_id: projectIds.campus,
    started_at: '2026-10-05T15:50:00Z',
    finished_at: '2026-10-05T16:20:00Z',
  }),
  run({
    id: runIds.libraryMain1,
    number: 1,
    step_count: 9,
    thread_id: threadIds.libraryMain,
    project_id: projectIds.library,
    status: 'running',
    current_stage: 'interviewing',
    usage: usage(0.06, 125_000, 6_400),
    last_event_id: 22,
    started_at: '2026-10-03T10:10:00Z',
    finished_at: null,
  }),
  run({
    id: runIds.laundryMain1,
    number: 1,
    thread_id: threadIds.laundryMain,
    project_id: projectIds.laundry,
    started_at: '2026-09-20T08:40:00Z',
    finished_at: '2026-09-20T09:00:00Z',
  }),
]

const mentorRun3Statuses = {
  running: { status: 'running', current_stage: 'analysis' },
  waiting: { status: 'interrupted', current_stage: 'analysis_review' },
  failed: { status: 'failed', current_stage: 'analysis' },
  done: { status: 'succeeded', current_stage: 'done' },
} as const satisfies Record<MockRunStatus, Pick<Run, 'status' | 'current_stage'>>

// The last event of the run of the API examples: 246 while it waits, as in the examples.
const mentorRun3LastEventIds = {
  running: 241,
  waiting: 246,
  failed: 243,
  done: 290,
} as const satisfies Record<MockRunStatus, number>

/** The run of the API examples, in the given scenario. */
function mentorRun3(scenario: MockRunStatus): Run {
  const steps = mentorRun3Steps(scenario)
  const last = steps.at(-1)
  return run({
    id: runIds.mentorMain3,
    thread_id: threadIds.mentorMain,
    project_id: projectIds.mentor,
    number: 3,
    ...mentorRun3Statuses[scenario],
    retry_of_run_id: runIds.mentorMain2,
    error:
      scenario === 'failed'
        ? {
            code: 'provider_error',
            message: 'The model provider failed, after the retries and the fallback models.',
            stage: 'analysis',
          }
        : null,
    usage: {
      input_tokens: 48210,
      output_tokens: 9930,
      cache_read_tokens: 31500,
      cache_write_tokens: 6200,
      cost_usd: scenario === 'done' ? 0.71 : 0.42,
      duration_ms: 214000,
    },
    step_count: steps.length,
    last_event_id: mentorRun3LastEventIds[scenario],
    started_at: '2026-10-06T08:30:01Z',
    finished_at: scenario === 'failed' || scenario === 'done' ? (last?.finished_at ?? null) : null,
  })
}

interface StepSpec {
  node: string
  agentRole: string | null
  stage: string
  seconds: number
  costUsd?: number
  subject?: string
  produced?: RunStep['produced']
  /** The notes of the step, each written some seconds after the step starts. */
  notes?: (Omit<RunStep['notes'][number], 'created_at'> & { afterSeconds: number })[]
}

function buildSteps(
  runId: string,
  runIndex: number,
  startedAt: string,
  specs: StepSpec[],
): RunStep[] {
  let clock = Date.parse(startedAt)
  return specs.map((spec, index) => {
    const start = clock
    clock += spec.seconds * 1000
    const costUsd = spec.costUsd ?? 0
    return {
      id: buildStepId(runIndex, index + 1),
      run_id: runId,
      sequence: index + 1,
      node: spec.node,
      agent_role: spec.agentRole,
      stage: spec.stage,
      status: 'succeeded',
      iteration: 0,
      subject_item_id: spec.subject ?? null,
      model_id:
        spec.agentRole === null ? null : (defaultRunConfigFixture.models[spec.agentRole] ?? null),
      llm_calls: spec.agentRole === null ? 0 : 1,
      usage:
        spec.agentRole === null
          ? { ...noUsage, duration_ms: spec.seconds * 1000 }
          : usage(costUsd, spec.seconds * 1000, Math.round(costUsd * 120_000)),
      produced: spec.produced ?? [],
      notes: (spec.notes ?? []).map(({ afterSeconds, ...note }) => ({
        ...note,
        created_at: isoTime(new Date(start + afterSeconds * 1000)),
      })),
      recap:
        spec.agentRole === null
          ? null
          : {
              reason: 'start',
              iteration: 0,
              directive_ids: [],
              created: (spec.produced ?? []).map((item) => ({ key: item.key, title: item.key })),
              changed: [],
              superseded: [],
              links_added: 0,
              agent_notes: [],
            },
      error: null,
      started_at: isoTime(new Date(start)),
      finished_at: isoTime(new Date(clock)),
    }
  })
}

function interviewSpecs(projectId: string, personaIndex: number, turns: number): StepSpec[] {
  const personaKey = `PER-00${String(personaIndex + 1)}`
  const subject = itemIdOf(projectId, personaKey)
  return Array.from({ length: turns * 2 }, (_, index) => {
    const isAsking = index % 2 === 0
    return {
      node: isAsking ? 'interviewer' : 'persona_agent',
      agentRole: isAsking ? 'interviewer' : 'persona_agent',
      stage: 'interviewing',
      seconds: 8,
      costUsd: 0.004,
      subject,
      produced: [
        {
          item_id: itemIdOf(
            projectId,
            `${personaKey}#${String(index + 1)}`,
            `9d01${String(personaIndex)}${String(index).padStart(3, '0')}-0000-4000-8000-000000000001`,
          ),
          kind: 'interview_message',
          key: `${personaKey}#${String(index + 1)}`,
          version: 1,
        },
      ],
    }
  })
}

const personas = ['PER-001', 'PER-002', 'PER-003'].map((key) => ({
  item_id: itemIdOf(projectIds.mentor, key),
  kind: 'persona',
  key,
  version: 1,
}))

const mentorRun3Specs: StepSpec[] = [
  {
    node: 'planner',
    agentRole: 'planner',
    stage: 'planning',
    seconds: 9,
    costUsd: 0.015,
    notes: [
      {
        kind: 'doing',
        text: 'I read your idea and listed who it affects: **mentors**, **mentees** and the **program staff**.',
        afterSeconds: 3,
      },
    ],
  },
  {
    node: 'persona_generator',
    agentRole: 'persona_generator',
    stage: 'persona_generation',
    seconds: 18,
    costUsd: 0.03,
    produced: personas,
  },
  { node: 'checkpoint_personas', agentRole: null, stage: 'persona_review', seconds: 95 },
  ...interviewSpecs(projectIds.mentor, 0, 12),
  ...interviewSpecs(projectIds.mentor, 1, 9),
  ...interviewSpecs(projectIds.mentor, 2, 10),
  {
    node: 'analyst',
    agentRole: 'analyst',
    stage: 'analysis',
    seconds: 53,
    costUsd: 0.065,
    notes: [
      {
        kind: 'doing',
        text: 'I compared what the three people said about booking a session.',
        afterSeconds: 10,
      },
      {
        kind: 'finding',
        text: 'Two of them **disagree** on who approves a session:\n\n- the coordinator wants to approve every one\n- the mentees want to book in a few minutes',
        afterSeconds: 40,
      },
    ],
  },
  { node: 'checkpoint_analysis', agentRole: null, stage: 'analysis_review', seconds: 140 },
  {
    node: 'requirement_engineer',
    agentRole: 'requirement_engineer',
    stage: 'specification',
    seconds: 64,
    costUsd: 0.12,
  },
  { node: 'checkpoint_spec', agentRole: null, stage: 'specification_review', seconds: 210 },
  {
    node: 'backlog_manager',
    agentRole: 'backlog_manager',
    stage: 'backlog',
    seconds: 41,
    costUsd: 0.09,
  },
  { node: 'validator', agentRole: 'validator', stage: 'validation', seconds: 37, costUsd: 0.08 },
]

// The sequence of the analyst step and of the analysis checkpoint.
const ANALYST_STEP = 66
const ANALYSIS_CHECKPOINT_STEP = 67

/** The steps of the run of the API examples, in the given scenario. */
function mentorRun3Steps(scenario: MockRunStatus): RunStep[] {
  const all = buildSteps(runIds.mentorMain3, 3, '2026-10-06T08:30:01Z', mentorRun3Specs)
  switch (scenario) {
    case 'done':
      return all
    case 'waiting':
      return all
        .slice(0, ANALYSIS_CHECKPOINT_STEP)
        .map((step) =>
          step.sequence === ANALYSIS_CHECKPOINT_STEP
            ? { ...step, status: 'running', finished_at: null }
            : step,
        )
    case 'running':
      return all
        .slice(0, ANALYST_STEP)
        .map((step) =>
          step.sequence === ANALYST_STEP ? { ...step, status: 'running', finished_at: null } : step,
        )
    case 'failed':
      return all.slice(0, ANALYST_STEP).map((step) =>
        step.sequence === ANALYST_STEP
          ? {
              ...step,
              status: 'failed',
              error: 'The model provider failed, after the retries and the fallback models.',
            }
          : step,
      )
  }
}

const libraryRunSteps = buildSteps(runIds.libraryMain1, 6, '2026-10-03T10:10:00Z', [
  { node: 'planner', agentRole: 'planner', stage: 'planning', seconds: 11, costUsd: 0.016 },
  {
    node: 'persona_generator',
    agentRole: 'persona_generator',
    stage: 'persona_generation',
    seconds: 15,
    costUsd: 0.028,
    produced: ['PER-001', 'PER-002', 'PER-003'].map((key) => ({
      item_id: itemIdOf(projectIds.library, key),
      kind: 'persona',
      key,
      version: 1,
    })),
  },
  { node: 'checkpoint_personas', agentRole: null, stage: 'persona_review', seconds: 60 },
  // The interviews run one after another: Mai is done, Phong runs, and Phuc has not started.
  ...interviewSpecs(projectIds.library, 0, 2),
  ...interviewSpecs(projectIds.library, 1, 1),
]).map((step) =>
  step.sequence === 9 ? { ...step, status: 'running' as const, finished_at: null } : step,
)

/** Every run of the mock data, with the run of the API examples in the given scenario. */
export function runFixtures(scenario: MockRunStatus): Run[] {
  return [...finishedRuns, mentorRun3(scenario)]
}

// The first run went through the whole workflow; the second failed at the specification.
const mentorRun1Steps = buildSteps(runIds.mentorMain1, 1, '2026-10-02T08:10:01Z', mentorRun3Specs)
const mentorRun2Steps = buildSteps(
  runIds.mentorMain2,
  2,
  '2026-10-04T10:00:01Z',
  mentorRun3Specs.slice(0, 68),
).map((step) =>
  step.sequence === 68
    ? {
        ...step,
        status: 'failed' as const,
        error: 'The next model call would exceed the cost limit of the run.',
      }
    : step,
)

/** The steps of a run. Runs without a script here have none. */
export function runStepFixtures(runId: string, scenario: MockRunStatus): RunStep[] {
  if (runId === runIds.mentorMain1) return mentorRun1Steps
  if (runId === runIds.mentorMain2) return mentorRun2Steps
  if (runId === runIds.mentorMain3) return mentorRun3Steps(scenario)
  if (runId === runIds.libraryMain1) return libraryRunSteps
  const finished = finishedRuns.find(({ id }) => id === runId)
  return finished === undefined ? [] : scriptedSteps(finished, 50 + finishedRuns.indexOf(finished))
}

/** A run of the mock data with the usual fields; `fields` change what differs. */
export const buildRun = run

/** A step of a run with the usual fields; `fields` change what differs. The id follows the sequence. */
export function buildStep(fields: Partial<RunStep> & Pick<RunStep, 'sequence'>): RunStep {
  return {
    id: `s${String(fields.sequence)}`,
    run_id: 'r1',
    node: 'interviewer',
    agent_role: null,
    stage: 'interviewing',
    status: 'succeeded',
    iteration: 0,
    subject_item_id: null,
    model_id: null,
    llm_calls: 0,
    usage: noUsage,
    produced: [],
    notes: [],
    recap: null,
    error: null,
    started_at: '2026-10-01T00:00:00Z',
    finished_at: null,
    ...fields,
  }
}

/** The item that a step produced, with the key it was given. */
export function producedItems(sequence: number, key: string): RunStep['produced'] {
  return [{ item_id: `i${String(sequence)}`, kind: 'interview_message', key, version: 1 }]
}

// How far a run without a script of its own went, in the steps of the main run: a running or a
// stopped run is in the interviews, a failed one failed at the analysis, and one that waits is at
// the analysis review.
const scriptedStepCounts = {
  running: 6,
  interrupted: ANALYSIS_CHECKPOINT_STEP,
  failed: ANALYST_STEP,
  cancelled: 9,
} as const

/** How many steps of the workflow a run that has no script of its own has reached. */
function scriptedStepCount(runItem: Run): number {
  if (runItem.status === 'succeeded') return mentorRun3Specs.length
  if (runItem.status === 'queued') return 0
  if (runItem.status === 'interrupted' && runItem.current_stage === 'persona_review') return 3
  return scriptedStepCounts[runItem.status]
}

/**
 * The steps of a run that has no script of its own: the first steps of the workflow, as many as
 * the state of the run reached. A run that ended well has them all; one that failed has its last
 * step failed, and one that runs has its last step running.
 */
export function scriptedSteps(runItem: Run, runIndex: number): RunStep[] {
  const count = scriptedStepCount(runItem)
  const steps = buildSteps(
    runItem.id,
    runIndex,
    runItem.started_at ?? '2026-10-01T09:00:00Z',
    mentorRun3Specs.slice(0, count),
  )
  return steps.map((step) => {
    if (step.sequence !== count) return step
    if (runItem.status === 'failed') {
      return {
        ...step,
        status: 'failed' as const,
        error: runItem.error?.message ?? 'The step failed.',
      }
    }
    if (runItem.status === 'running' || runItem.status === 'interrupted') {
      return { ...step, status: 'running' as const, finished_at: null }
    }
    return step
  })
}
