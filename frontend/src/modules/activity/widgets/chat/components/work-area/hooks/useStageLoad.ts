import { type Run, useStageProgress } from '@/modules/run/entities'

import type { ChatState } from '../../../chat-state.types'
import { stageLoadOf } from '../stage.utils'
import { useLoadFailureToast } from './useLoadFailureToast'

/**
 * How far the work area knows who is at work (`stageLoadOf`), from the load of the chat and of the
 * stages of the run on screen; a failure of either says itself in a toast, which tries both again.
 */
export function useStageLoad(
  run: Run | null,
  projectId: string,
  chat: { state: ChatState; retry: () => void },
) {
  const progress = useStageProgress(run, projectId)

  useLoadFailureToast({
    id: `activity-load-${projectId}`,
    isFailed: chat.state === 'error' || progress.state === 'error',
    retry: () => {
      chat.retry()
      if (progress.state === 'error') progress.retry()
    },
  })

  return stageLoadOf({ run, chat: chat.state, progress: progress.state })
}
