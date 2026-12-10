import { mkdir } from 'node:fs/promises'

import type { Page } from '@playwright/test'

import type { ApiInterrupt, ApiSteps } from '../shared/api'
import { userViewUrl } from '../shared/backend-env.constants'
import { test } from '../shared/fixtures.utils'
import { reviewNodes } from '../shared/reviews.constants'
import { demoOutput, idea, note, projectName, runConfig } from './demo.data'
import { readDemoRun, saveDemoRun, shootDemo } from './demo-run.utils'

const POLL_MS = 15_000
/** The review where the planner asks what the idea leaves open. */
const PLAN_REVIEW = 'checkpoint_plan'
/** The time for the messages to show and the agents to take their places. */
const SCENE_SETTLE_MS = 6_000
const RUN_TIMEOUT_MS = 3 * 60 * 60 * 1000
const MAX_RETRIES = 2

/** Writes the progress of the run, which takes long, to the output of the test. */
function report(line: string) {
  process.stdout.write(`${line}\n`)
}

/** Takes the two ways the user view shows a project: the stage of the agents and the chat. */
async function shootProject(page: Page, projectId: string, name: string) {
  const project = `${userViewUrl}/projects/${projectId}`
  await page.goto(project)
  await page.locator('[data-slot="playground-stage"]').waitFor()
  await shootDemo(page, `${name}-stage`)
  await page.goto(`${project}?work=chat`)
  await shootDemo(page, `${name}-chat`)
}

/** Takes the idea on the start page, then makes the project and starts the run through the API. */
async function startDemo(page: Page, api: ApiSteps) {
  await page.goto(`${userViewUrl}/`)
  await page.getByRole('textbox', { name: 'What do you want to build?' }).fill(idea)
  await shootDemo(page, '01-start')

  const projectId = await api.createProject(projectName)
  await api.uploadDocument(projectId, note, { title: note.title })
  const threadId = await api.createThread(projectId)
  const run = await api.sendMessage(threadId, idea, {
    reviews: [PLAN_REVIEW, ...Object.values(reviewNodes)],
    runConfig,
  })
  const demo = { projectId, runId: run.id }
  await saveDemoRun(demo)
  return demo
}

/** Takes the stage with its messages dismissed, so that the agents at work are seen whole. */
async function shootScene(page: Page, projectId: string, name: string) {
  await page.goto(`${userViewUrl}/projects/${projectId}`)
  await page.locator('[data-slot="playground-stage"]').waitFor()
  await page.waitForTimeout(SCENE_SETTLE_MS)
  // In one step in the page: a message that leaves by itself must not be waited for.
  await page.getByRole('status').evaluateAll((cards) => {
    for (const card of cards) {
      card.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    }
  })
  await shootDemo(page, `${name}-scene`)
}

/** Approves the review, and answers each question with its default or its first choice. */
async function approve(api: ApiSteps, review: ApiInterrupt) {
  const answers = Object.fromEntries(
    review.questions.map((question) => [
      question.key,
      question.default_answer ?? {
        choice_keys: question.choices.slice(0, 1).map((choice) => choice.key),
        text: question.choices.length === 0 ? 'No preference.' : null,
        number: null,
      },
    ]),
  )
  const option = review.options.find((candidate) => candidate.approves)?.key
  await api.resumeRun(review, {
    ...(option === undefined ? {} : { option }),
    ...(review.questions.length === 0 ? {} : { answers }),
  })
}

/**
 * Runs the case on the real models and takes the screens while it works: each stage once and each
 * review before it is approved. It goes on with the run of an earlier call when there is one, and
 * costs money.
 */
test('runs the demonstration case and takes its screens', async ({ page, api }) => {
  test.setTimeout(RUN_TIMEOUT_MS)
  await mkdir(demoOutput, { recursive: true })
  const demo = (await readDemoRun()) ?? (await startDemo(page, api))
  const seen = new Set<string>()
  let { runId } = demo
  let retries = 0

  for (;;) {
    const run = await api.getRun(runId)
    if (run.status === 'succeeded') break
    if (run.status === 'cancelled') throw new Error('The run was cancelled.')
    if (run.status === 'failed') {
      const failed = (await api.listSteps(runId)).findLast((step) => step.status === 'failed')
      if (failed === undefined || retries === MAX_RETRIES) {
        throw new Error(`The run failed in ${String(run.error?.stage)}: ${String(run.error?.code)}`)
      }
      retries += 1
      report(`retry ${String(retries)} from ${failed.node}: ${String(run.error?.code)}`)
      const reply = await api.retryRun(runId, failed.id)
      runId = reply.body.id
      await saveDemoRun({ ...demo, runId })
    }
    if (run.status === 'interrupted') {
      const review = await api.pendingReview(runId)
      if (review !== null) {
        report(`review ${review.node}`)
        await shootProject(page, demo.projectId, `review-${review.node}`)
        await approve(api, review)
      }
    }
    if (run.status === 'running' && !seen.has(run.current_stage)) {
      seen.add(run.current_stage)
      report(`stage ${run.current_stage}`)
      await shootProject(page, demo.projectId, `working-${run.current_stage}`)
      await shootScene(page, demo.projectId, `working-${run.current_stage}`)
    }
    await page.waitForTimeout(POLL_MS)
  }
  await shootProject(page, demo.projectId, 'finished')
})
