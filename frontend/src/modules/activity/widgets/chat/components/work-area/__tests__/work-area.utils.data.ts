import { buildRun } from '@/mocks/runs/fixtures/runs.fixtures'
import { projectIds, runIds, threadIds } from '@/mocks/shared/db'
import type { StageProgress } from '@/modules/run/entities'

import type { AgentModelChoice, WorkAgents } from '../work-area.types'

/** A stage of a run with the stages under it; only its key and its children say anything here. */
const stage = (key: string, children: StageProgress[] = []) =>
  ({ key, children }) as unknown as StageProgress

/** An agent that works in a stage. */
const agent = (role: string, stageKey: string) => ({
  role,
  label: role,
  stage: stageKey,
  stageTitle: stageKey,
})

/** Planning, then analysis with its review under it, then writing. */
export const stages = [
  stage('planning'),
  stage('analysis', [stage('analysis_review')]),
  stage('writing'),
]

export const agents: WorkAgents = {
  main: [agent('planner', 'planning'), agent('analyst', 'analysis'), agent('writer', 'writing')],
  assistance: [agent('assistant', 'assisting')],
}

const run = (workflow_name: string) =>
  buildRun({
    id: runIds.mentorMain3,
    thread_id: threadIds.mentorMain,
    project_id: projectIds.mentor,
    number: 3,
    workflow_name,
  })

const requirements = run('requirements_engineering')

export const currentAgentCases = [
  {
    name: 'takes the agent of the stage the run is at',
    run: requirements,
    stageKey: 'writing',
    role: 'writer',
  },
  {
    name: 'takes the agent of the stage before one with no agent, such as a review',
    run: requirements,
    stageKey: 'analysis_review',
    role: 'analyst',
  },
  {
    name: 'takes the first agent before the stages are known',
    run: requirements,
    stageKey: undefined,
    role: 'planner',
  },
  { name: 'takes the first agent without a run', run: null, stageKey: undefined, role: 'planner' },
  {
    name: 'takes the agent of the assistance for a run of its workflow',
    run: run('assistance'),
    stageKey: 'writing',
    role: 'assistant',
  },
  {
    name: 'takes the agent whose step runs, over the first one of its stage',
    run: requirements,
    stageKey: 'writing',
    workingRole: 'analyst',
    role: 'analyst',
  },
]

export const railFitCases = [
  {
    name: 'keeps a rail that fits whole',
    viewportHeight: 1000,
    top: 100,
    length: 600,
    fit: { scale: 1, maxLength: null },
  },
  {
    name: 'shrinks a rail to the room between its top and the prompt',
    viewportHeight: 736,
    top: 160,
    length: 600,
    fit: { scale: 0.8, maxLength: null },
  },
  {
    name: 'stops at the least share, and says the length it scrolls past',
    viewportHeight: 556,
    top: 160,
    length: 600,
    fit: { scale: 0.6, maxLength: 500 },
  },
  {
    name: 'keeps room for a face, never less than nothing, in a window lower than the rail begins',
    viewportHeight: 200,
    top: 160,
    length: 600,
    fit: { scale: 0.6, maxLength: 56 / 0.6 },
  },
  {
    name: 'leaves a rail with no length yet whole',
    viewportHeight: 200,
    top: 160,
    length: 0,
    fit: { scale: 1, maxLength: null },
  },
]

/** A choice of a model that has loaded, with the name of what is chosen. */
const loadedChoice = (chosenName: string | null): AgentModelChoice => ({
  state: 'success',
  chosenId: chosenName,
  chosenName,
  options: [],
  choose: () => undefined,
})

export const modelSummaryCases: { name: string; model: AgentModelChoice; summary: string }[] = [
  { name: 'the models load', model: { state: 'pending' }, summary: 'Loading' },
  {
    name: 'the models cannot load',
    model: { state: 'error', retry: () => undefined },
    summary: 'Unavailable',
  },
  { name: 'no model is chosen', model: loadedChoice(null), summary: 'Server default' },
  { name: 'a model is chosen', model: loadedChoice('Claude Opus 5'), summary: 'Claude Opus 5' },
]
