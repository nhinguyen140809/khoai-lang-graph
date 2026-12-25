import { isQueuedOrRunning } from '@/modules/run/entities/@x/project'
import { useProjectThreads } from '@/modules/thread/entities/@x/project'
import { pageItems } from '@/shared/api/query-client'

/**
 * Whether a run of any thread of the project is queued or running, read from the latest run
 * status of each thread. False while the threads load or fail to load. The thread lists load
 * again as the runs go on, so the answer follows them.
 */
export function useHasQueuedOrRunningRun(projectId: string): boolean {
  const threads = useProjectThreads(projectId)
  if (threads.data === undefined) return false
  // Every thread of a project fits the first page today, so the loaded pages hold them all.
  return pageItems(threads.data).some(
    ({ latest_run_status: status }) => status !== null && isQueuedOrRunning(status),
  )
}
