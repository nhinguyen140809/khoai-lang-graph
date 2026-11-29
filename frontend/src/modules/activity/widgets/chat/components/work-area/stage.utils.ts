import type { LatestStepNote } from '@/modules/activity/entities'
import {
  type Run,
  type StageProgressResult,
  type WorkEntry,
  workMoodOf,
} from '@/modules/run/entities'
import {
  placeOf,
  sceneActorSize,
  type SceneCell,
  sceneColumnWidth,
  type WalkPace,
} from '@/shared/components/background'
import type { Mood } from '@/shared/components/face'
import { clamp } from '@/shared/lib/numbers'

import type { ChatState } from '../../chat-state.types'
import {
  stageColumns,
  stageHeight,
  stageLeastScale,
  stageRows,
  stageTalkColumns,
} from './work-area.constants'
import type { BubbleSide, StageLoad, StagePart, StageView } from './work-area.types'

/** The phase of a run that is at work now; none while the run does not work. */
function phaseAtWorkOf(run: Run | null, work: WorkEntry | undefined): WorkEntry | undefined {
  return run?.status === 'running' && work?.status === 'running' ? work : undefined
}

/** The latest note of the run when the phase wrote it, so that an agent never says the note of another. */
function noteOf(
  note: LatestStepNote | null | undefined,
  phase: WorkEntry | undefined,
): LatestStepNote | null {
  const isOfPhase = phase?.notes.some(({ created_at }) => created_at === note?.note.created_at)
  return isOfPhase === true ? (note ?? null) : null
}

/** The statuses of a run that the agent says in words, since it has no note to say: the work waits for the user, or has failed. */
const saysStatus: readonly Run['status'][] = ['interrupted', 'failed']

/**
 * What the stage shows of a run: its agent in the mood of the phase at work, else of the status of
 * the run, with the acts of its work and the latest note it wrote while it works; the status in
 * words while the work waits or has failed; under them the title of the stage, else the status.
 */
export function stageViewOf({
  run,
  look,
  work,
  note,
  acts,
  stageTitle,
}: {
  run: Run | null
  /** How the status of the run shows. */
  look: { mood: Mood; label: string }
  /** The last phase of the work of the run. */
  work: WorkEntry | undefined
  note: LatestStepNote | null | undefined
  acts: readonly string[]
  stageTitle: string | undefined
}): StageView {
  const phase = phaseAtWorkOf(run, work)
  return {
    mood: phase === undefined ? look.mood : workMoodOf(phase),
    acts: run?.status === 'running' ? acts : [],
    note: noteOf(note, phase),
    line: run !== null && saysStatus.includes(run.status) ? look.label : undefined,
    caption: run === null ? undefined : (stageTitle ?? look.label),
    subjectItemId: phase?.subjectItemId ?? undefined,
  }
}

/** The share of their size that the actors are drawn at in a stage of a height: all of it when they fit, never less than the least. */
export function stageScaleOf(height: number | undefined): number {
  if (height === undefined) return 1
  return clamp(height / stageHeight, { min: stageLeastScale, max: 1 })
}

/**
 * How far it is known who is at work: with a run on screen its stages tell, so they must have
 * loaded; without one the chat must have loaded, to say that there is none.
 */
export function stageLoadOf({
  run,
  chat,
  progress,
}: {
  run: Run | null
  chat: ChatState
  progress: StageProgressResult['state']
}): StageLoad {
  if (run !== null) return progress === 'success' ? 'ready' : progress
  return chat === 'pending' || chat === 'error' ? chat : 'ready'
}

/**
 * How the actors of the stage move: they stand where they are while the chat covers them, stand at
 * home while the work waits for the user or has failed, where what they say is read, and else walk
 * about, at work or idle.
 */
export function walkPaceOf(status: Run['status'] | undefined, isCovered: boolean): WalkPace {
  if (isCovered) return 'hold'
  return status !== undefined && saysStatus.includes(status) ? 'home' : 'wander'
}

/** The id that an actor of the stage of a project walks by, one among all the scenes. */
export function actorIdOf(projectId: string, key: string): string {
  return `${projectId}:${key}`
}

/** How many columns to each side of the middle fit a stage of a width, at least one and at most as many as asked. */
function reachOf(width: number | undefined, most: number): number {
  if (width === undefined) return most
  const fitting = Math.floor((width - sceneActorSize.width) / 2 / sceneColumnWidth)
  return clamp(fitting, { min: 1, max: most })
}

/**
 * Where the actors of a stage of a width walk: the agent over the whole of it when it is alone, and
 * with a persona the agent on the left and the persona on the right, so that they stay face to face.
 */
export function stagePartsOf(
  width: number | undefined,
  hasGuest: boolean,
): { agent: StagePart; guest: StagePart } {
  const reach = reachOf(width, hasGuest ? stageTalkColumns : stageColumns)
  return {
    agent: {
      home: { column: hasGuest ? -1 : 0, row: 0 },
      area: { columns: [-reach, hasGuest ? -1 : reach], rows: stageRows },
    },
    guest: { home: { column: 1, row: 0 }, area: { columns: [1, reach], rows: stageRows } },
  }
}

/**
 * The side of the agent that has more room for what it says, from the cells of the actors: up to
 * the persona on its right, if any, else up to the edge of a stage of that width.
 */
export function bubbleSideOf({
  width,
  agent,
  guest,
}: {
  width: number | undefined
  agent: SceneCell
  guest: SceneCell | undefined
}): BubbleSide {
  const agentX = placeOf(agent).x
  const guestX = guest === undefined ? undefined : placeOf(guest).x
  const half = width === undefined ? Number.MAX_SAFE_INTEGER : width / 2
  const figureHalf = sceneActorSize.figure / 2
  const rightEdge = guestX === undefined ? half : guestX - figureHalf
  const leftRoom = agentX - figureHalf + half
  const rightRoom = rightEdge - (agentX + figureHalf)
  return rightRoom >= leftRoom ? 'right' : 'left'
}
