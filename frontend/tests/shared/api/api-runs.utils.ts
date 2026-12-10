import { expect } from '@playwright/test'

import { backendUrl } from '../backend-env.constants'
import type { ApiClient } from './api-client.utils'
import {
  type ApiPage,
  expectAccepted,
  expectCreated,
  expectNoContent,
  expectOk,
  expectPage,
} from './api-responses.utils'

export type RunStatus = 'queued' | 'running' | 'interrupted' | 'succeeded' | 'failed' | 'cancelled'

/** The parts of a run that the tests read. */
export interface ApiRun {
  id: string
  thread_id: string
  project_id: string
  number: number
  status: RunStatus
  current_stage: string
  step_count: number
  workflow_name?: string
  retry_of_run_id: string | null
  error: { code: string; message: string; stage: string } | null
}

export interface ApiOption {
  key: string
  label: string
  requires_feedback: boolean
  approves: boolean
  suggested_feedback?: string
}

export interface ApiQuestion {
  key: string
  type: string
  prompt: string
  required: boolean
  source: string
  choices: { key: string; label: string; requires_text: boolean }[]
  default_answer: { choice_keys: string[]; text: string | null; number: number | null } | null
}

/** What a run waits for. */
export interface ApiInterrupt {
  id: string
  run_id: string
  node: string
  prompt: string
  status: string
  /** `ask` for a pause that asks questions and holds no document, `review` for one that does. */
  purpose: 'ask' | 'review'
  options: ApiOption[]
  questions: ApiQuestion[]
  allow_edits: boolean
  review_artifacts: { artifact_id: string; kind: string; title: string; version: number }[]
}

export interface ApiStep {
  id: string
  sequence: number
  node: string
  status: string
  notes: { kind: string; text: string; tool: string | null; created_at: string }[]
}

export interface ApiItem {
  id: string
  key: string
  kind: string
  version: number
  content: Record<string, unknown>
}

export interface ApiArtifact {
  id: string
  kind: string
  title: string
  version: number
}

export interface ApiExport {
  id: string
  template: string
  format: string
  status: string
  file_name: string
  size_bytes: number
  download_url: string
}

interface ApiProject {
  id: string
  name: string
}

interface ApiThread {
  id: string
}

/** Makes a project with this name and gives its id. */
export async function createProject(api: ApiClient, name: string): Promise<string> {
  const project = expectCreated(await api.post<ApiProject>('/projects', { name }))
  return project.id
}

/** Makes a thread in the project and gives its id. */
export async function createThread(api: ApiClient, projectId: string): Promise<string> {
  const thread = expectCreated(await api.post<ApiThread>(`/projects/${projectId}/threads`))
  return thread.id
}

interface SendOptions {
  /** The reviews the run stops at; none by default, so that the run goes on to its end. */
  reviews?: string[]
  /** The most steps the run may take; the server default when it is not given. */
  maxSteps?: number
  idempotencyKey?: string | undefined
  /** Other fields of the run, such as the language of the results and the parameters of the workflow. */
  runConfig?: Record<string, unknown>
}

/**
 * Sends a message about the work to the thread, which starts a run, and gives that run as it
 * started. The request answers with the run of the assistant that is deciding what the message is;
 * the run of the work is the one that the message ends in once it has decided.
 */
export async function sendMessage(
  api: ApiClient,
  threadId: string,
  content: string,
  { reviews = [], maxSteps, idempotencyKey, runConfig }: SendOptions = {},
): Promise<ApiRun> {
  const created = expectCreated(
    await api.post<{ message: { id: string }; run: ApiRun }>(
      `/threads/${threadId}/messages`,
      {
        content,
        run_config: {
          review_checkpoints: reviews,
          ...(maxSteps === undefined ? {} : { max_steps: maxSteps }),
          ...runConfig,
        },
      },
      { idempotencyKey },
    ),
  )
  if (created.run.workflow_name !== 'assistance') return created.run
  let runId = created.run.id
  await expect
    .poll(
      async () => {
        const { items } = expectPage(
          await api.get<ApiPage<{ id: string; run_id: string | null }>>(
            `/threads/${threadId}/messages`,
            { limit: 100 },
          ),
        )
        runId = items.find(({ id }) => id === created.message.id)?.run_id ?? runId
        return runId
      },
      { message: 'the message to join the run of the work' },
    )
    .not.toBe(created.run.id)
  return getRun(api, runId)
}

/** Makes a project and a thread and starts a run in it: the setup that most tests begin with. */
export async function startRun(
  api: ApiClient,
  content: string,
  options: SendOptions = {},
): Promise<{ projectId: string; threadId: string; run: ApiRun }> {
  const projectId = await createProject(api, `Project of ${content.slice(0, 30)}`)
  const threadId = await createThread(api, projectId)
  const run = await sendMessage(api, threadId, content, options)
  return { projectId, threadId, run }
}

/** Reads a run. */
export async function getRun(api: ApiClient, runId: string): Promise<ApiRun> {
  return expectOk(await api.get<ApiRun>(`/runs/${runId}`))
}

/** Waits until the run has one of these statuses, and gives it. */
export async function waitForRun(
  api: ApiClient,
  runId: string,
  statuses: RunStatus[],
  timeout = 30_000,
): Promise<ApiRun> {
  await expect
    .poll(async () => (await getRun(api, runId)).status, {
      timeout,
      message: `the run to be ${statuses.join(' or ')}`,
    })
    .toMatch(new RegExp(`^(${statuses.join('|')})$`))
  return getRun(api, runId)
}

/** The review that the run waits at now, or null when it waits for none. */
export async function pendingReview(api: ApiClient, runId: string): Promise<ApiInterrupt | null> {
  const page = expectPage(
    await api.get<ApiPage<ApiInterrupt>>(`/runs/${runId}/interrupts`, {
      status: 'pending',
      limit: 1,
    }),
  )
  return page.items[0] ?? null
}

/**
 * Waits until the run stops, at a question or at a review, and gives what it waits for. With
 * `after`, the pause that has that id does not count: the run is still answering it.
 */
export async function waitForPause(
  api: ApiClient,
  runId: string,
  after?: string,
): Promise<ApiInterrupt> {
  const seen: { pause: ApiInterrupt | null } = { pause: null }
  await expect
    .poll(
      async () => {
        const pause = await pendingReview(api, runId)
        seen.pause = pause !== null && pause.id !== after ? pause : null
        return seen.pause
      },
      { timeout: 30_000, message: 'the run to wait at a review' },
    )
    .not.toBeNull()
  if (seen.pause === null) throw new Error(`The run ${runId} waits for no review.`)
  return seen.pause
}

/**
 * Waits until the run stops at a review, and gives what it waits for. The questions that agents
 * ask before a review are answered with their defaults, as a user with no wish about them does.
 */
export async function waitForReview(
  api: ApiClient,
  runId: string,
  after?: string,
): Promise<ApiInterrupt> {
  let pause = await waitForPause(api, runId, after)
  while (pause.purpose === 'ask') {
    await resumeRun(api, pause, {})
    pause = await waitForPause(api, runId, pause.id)
  }
  return pause
}

interface Answer {
  option?: string
  feedback?: string
  answers?: Record<string, unknown>
  modified_items?: { item_id: string; version: number }[]
}

/** The reply to the answer of a review, as it is, for a test that expects it to be refused. */
export function answerReview(api: ApiClient, review: ApiInterrupt, answer: Answer) {
  return api.post(`/runs/${review.run_id}/resume`, { interrupt_id: review.id, ...answer })
}

/** Answers a review and checks that the run goes on. */
export async function resumeRun(api: ApiClient, review: ApiInterrupt, answer: Answer) {
  expectAccepted(await answerReview(api, review, answer))
}

/** Approves each review the run stops at, with the option that approves, until the run ends. */
export async function approveEveryReview(api: ApiClient, runId: string): Promise<ApiRun> {
  for (;;) {
    const run = await waitForRun(api, runId, ['interrupted', 'succeeded', 'failed', 'cancelled'])
    if (run.status !== 'interrupted') return run
    const review = await waitForReview(api, runId)
    const approving = review.options.find((option) => option.approves)
    await resumeRun(api, review, approving === undefined ? {} : { option: approving.key })
  }
}

/** Starts a run that goes to its end without a review, and waits until it has. */
export async function startFinishedRun(api: ApiClient, content: string) {
  const started = await startRun(api, content)
  const run = await waitForRun(api, started.run.id, ['succeeded'])
  return { ...started, run }
}

/** The steps of a run, in the order they ran. */
export async function listSteps(api: ApiClient, runId: string): Promise<ApiStep[]> {
  return expectPage(await api.get<ApiPage<ApiStep>>(`/runs/${runId}/steps`, { limit: 200 })).items
}

/** The reply to a request to run again from a step, as it is. */
export function retryRun(api: ApiClient, runId: string, fromStepId: string) {
  return api.post<ApiRun>(`/runs/${runId}/retry`, { from_step_id: fromStepId })
}

/** The reply to a request to stop a run, as it is. */
export function cancelRun(api: ApiClient, runId: string) {
  return api.post<ApiRun>(`/runs/${runId}/cancel`)
}

/** The artifacts of a project. */
export async function listArtifacts(api: ApiClient, projectId: string): Promise<ApiArtifact[]> {
  return expectPage(
    await api.get<ApiPage<ApiArtifact>>(`/projects/${projectId}/artifacts`, { limit: 200 }),
  ).items
}

/** The items of an artifact. */
export async function listItems(api: ApiClient, artifactId: string): Promise<ApiItem[]> {
  return expectPage(
    await api.get<ApiPage<ApiItem>>(`/artifacts/${artifactId}/items`, { limit: 200 }),
  ).items
}

/** The reply to the edit of the content of an item, as it is. */
export function editItem(api: ApiClient, item: ApiItem, content: Record<string, unknown>) {
  return api.patch<ApiItem>(`/items/${item.id}`, { content: { ...item.content, ...content } })
}

/** The reply to the request of an export of a project, as it is. */
export function createExport(api: ApiClient, projectId: string, template: string, format: string) {
  return api.post<ApiExport>(`/projects/${projectId}/exports`, { template, format })
}

/**
 * Makes each call of the scripted model of the demo server wait this many seconds, so that a run
 * can be watched while it works; zero puts it back. A test that sets it puts it back at the end.
 */
export async function setModelDelay(api: ApiClient, seconds: number) {
  expectNoContent(await api.postTo(`${backendUrl}/test-support/model-delay`, { seconds }))
}
