'use client'

import { recordChangeMessages } from '@/modules/artifact/entities/@x/documents'
import { useHasQueuedOrRunningRun } from '@/modules/project/entities/@x/documents'

/**
 * Why a version of a document of the project cannot be restored now, in the words of the user, or
 * null when it can: a run of a thread of the project is queued or running.
 */
export function useRestoreLockReason(projectId: string): string | null {
  return useHasQueuedOrRunningRun(projectId) ? recordChangeMessages.locked : null
}
