import { describe, expect, it } from 'vitest'

import { buildRun } from '@/mocks/runs/fixtures/runs.fixtures'
import type { LatestStepNote } from '@/modules/activity/entities'
import type { Run, WorkEntry } from '@/modules/run/entities'

import {
  actorIdOf,
  bubbleSideOf,
  stageLoadOf,
  stagePartsOf,
  stageScaleOf,
  stageViewOf,
  walkPaceOf,
} from '../stage.utils'
import {
  stageColumns,
  stageHeight,
  stageLeastScale,
  stageTalkColumns,
} from '../work-area.constants'

const runIn = (status: Run['status']) =>
  buildRun({ id: 'r1', thread_id: 't1', project_id: 'p1', number: 1, status })

const note: LatestStepNote = {
  note: { kind: 'doing', tool: null, text: 'Comparing.', created_at: '2026-10-06T08:42:00Z' },
  isInProgress: true,
}

/** A phase at work on a persona, which wrote the note. */
const phase: WorkEntry = {
  id: 's1',
  steps: [],
  stage: 'interviewing',
  node: 'interviewer',
  nodes: ['interviewer'],
  agentRole: 'interviewer',
  modelId: null,
  iteration: 0,
  subjectItemId: 'persona-1',
  subjectKey: 'PER-001',
  status: 'running',
  continues: false,
  startedAt: '2026-10-06T08:40:00Z',
  durationMs: null,
  costUsd: 0,
  created: [],
  changed: [],
  notes: [note.note],
  error: null,
}

const base = {
  look: { mood: 'waiting', label: 'Waiting for you' },
  work: phase,
  note,
  acts: ['interview'],
  stageTitle: 'Interviewing',
} as const

describe('stageViewOf', () => {
  it('shows the work of a run that works: its note, its acts and who it is about', () => {
    expect(stageViewOf({ ...base, run: runIn('running') })).toMatchObject({
      acts: ['interview'],
      note,
      line: undefined,
      caption: 'Interviewing',
      subjectItemId: 'persona-1',
    })
  })

  it('leaves out a note that the phase at work did not write', () => {
    const view = stageViewOf({ ...base, run: runIn('running'), work: { ...phase, notes: [] } })

    expect(view.note).toBeNull()
  })

  it('says the status, with no note and no act, while the work waits for the user', () => {
    expect(stageViewOf({ ...base, run: runIn('interrupted') })).toMatchObject({
      mood: 'waiting',
      acts: [],
      note: null,
      line: 'Waiting for you',
      subjectItemId: undefined,
    })
  })

  it('says nothing and names no stage without a run', () => {
    expect(stageViewOf({ ...base, run: null })).toMatchObject({
      line: undefined,
      caption: undefined,
    })
  })

  it('names the status under the stage of a run whose stage has no title', () => {
    const view = stageViewOf({ ...base, run: runIn('succeeded'), stageTitle: undefined })

    expect(view.caption).toBe('Waiting for you')
  })
})

describe('stageScaleOf', () => {
  it('draws the actors whole where they fit, smaller where they do not, never under the least', () => {
    expect(stageScaleOf(undefined)).toBe(1)
    expect(stageScaleOf(stageHeight * 2)).toBe(1)
    expect(stageScaleOf(stageHeight * 0.75)).toBe(0.75)
    expect(stageScaleOf(10)).toBe(stageLeastScale)
  })
})

describe('stageLoadOf', () => {
  const run = runIn('running')

  it.each([
    {
      name: 'the stages of the run load',
      run,
      chat: 'ready',
      progress: 'pending',
      load: 'pending',
    },
    { name: 'the stages of the run fail', run, chat: 'ready', progress: 'error', load: 'error' },
    // The run and its stages are enough: a chat that fails to load its messages hides no one.
    { name: 'the stages are there', run, chat: 'error', progress: 'success', load: 'ready' },
    { name: 'the chat loads', run: null, chat: 'pending', progress: 'success', load: 'pending' },
    { name: 'the chat fails', run: null, chat: 'error', progress: 'success', load: 'error' },
    { name: 'there is no run', run: null, chat: 'empty', progress: 'success', load: 'ready' },
  ] as const)('is $load when $name', ({ run: onScreen, chat, progress, load }) => {
    expect(stageLoadOf({ run: onScreen, chat, progress })).toBe(load)
  })
})

describe('walkPaceOf', () => {
  it.each([
    { status: 'running', isCovered: false, pace: 'wander' },
    { status: 'succeeded', isCovered: false, pace: 'wander' },
    { status: undefined, isCovered: false, pace: 'wander' },
    { status: 'interrupted', isCovered: false, pace: 'home' },
    { status: 'failed', isCovered: false, pace: 'home' },
    { status: 'running', isCovered: true, pace: 'hold' },
  ] as const)('is $pace for a $status run, covered: $isCovered', ({ status, isCovered, pace }) => {
    expect(walkPaceOf(status, isCovered)).toBe(pace)
  })
})

describe('actorIdOf', () => {
  it('keeps the actors of one project apart from those of another', () => {
    expect(actorIdOf('one', 'analyst')).not.toBe(actorIdOf('other', 'analyst'))
    expect(actorIdOf('one', 'analyst')).not.toBe(actorIdOf('one', 'interviewer'))
  })
})

describe('stagePartsOf', () => {
  it('gives the agent alone the whole width, from the middle', () => {
    const { agent } = stagePartsOf(undefined, false)

    expect(agent.home.column).toBe(0)
    expect(agent.area.columns).toEqual([-stageColumns, stageColumns])
  })

  it('keeps the agent left and the persona right of the middle', () => {
    const { agent, guest } = stagePartsOf(undefined, true)

    expect(agent.area.columns).toEqual([-stageTalkColumns, -1])
    expect(guest.area.columns).toEqual([1, stageTalkColumns])
  })

  it('walks fewer columns in a narrow stage, one at least', () => {
    expect(stagePartsOf(760, false).agent.area.columns).toEqual([-2, 2])
    expect(stagePartsOf(200, false).agent.area.columns).toEqual([-1, 1])
  })
})

describe('bubbleSideOf', () => {
  const near = (column: number) => ({ column, row: 0 })

  it.each([
    { name: 'right of an agent alone in the middle', agent: 0, guest: undefined, side: 'right' },
    { name: 'left of an agent alone on the right', agent: 2, guest: undefined, side: 'left' },
    { name: 'left of an agent close to the persona', agent: -1, guest: 1, side: 'left' },
    { name: 'right of an agent far from the persona', agent: -3, guest: 2, side: 'right' },
  ])('is on the $name', ({ agent, guest, side }) => {
    const cells = { agent: near(agent), guest: guest === undefined ? undefined : near(guest) }

    expect(bubbleSideOf({ width: 1370, ...cells })).toBe(side)
  })
})
