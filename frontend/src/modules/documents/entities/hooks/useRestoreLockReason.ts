'use client'

import { recordChangeMessages } from '@/modules/artifact/entities/@x/documents'
import { shownRun, useProjectRunResult } from '@/modules/project/entities/@x/documents'
import { isQueuedOrRunning } from '@/modules/run/entities/@x/documents'

/**
 * Why a version of a document of the project cannot be restored now, in the words of the user, or
 * null when it can: the run that the project shows works or waits to start.
 */
export function useRestoreLockReason(projectId: string): string | null {
  const run = shownRun(useProjectRunResult(projectId))
  return run !== null && isQueuedOrRunning(run.status) ? recordChangeMessages.locked : null
}
