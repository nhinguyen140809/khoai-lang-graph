import {
  type Run,
  stageNowOf,
  useRunActs,
  useRunLastWork,
  useRunStageTitle,
  useRunStatusLook,
  useStageProgress,
  useStageStatusLook,
} from '@/modules/run/entities'

import { stageViewOf } from '../stage.utils'
import type { StageView } from '../work-area.types'
import { useLatestStepNote } from './useLatestStepNote'

/**
 * What the stage of the playground shows of the run on screen (`stageViewOf`), with the tone of the
 * status of the stage the run is at, as its bar of stages marks it: neutral for a stage not started
 * or stopped, and without a run.
 */
export function useStageView(run: Run | null, projectId: string) {
  const look = useRunStatusLook(run?.status ?? null)
  const work = useRunLastWork(run)
  const note = useLatestStepNote(run)
  const acts = useRunActs(run)
  const stageTitle = useRunStageTitle(run)
  const view: StageView = stageViewOf({ run, look, work, note, acts, stageTitle })
  const progress = useStageProgress(run, projectId)
  const stageNow = progress.state === 'success' ? stageNowOf(progress.stages) : undefined
  const { tone } = useStageStatusLook(stageNow?.status ?? 'not_started')

  return { ...view, tone }
}
