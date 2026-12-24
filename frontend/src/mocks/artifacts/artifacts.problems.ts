import { isQueuedOrRunning } from '@/modules/run/entities'

import { allRuns } from '../runs/lookup/runs.lookup'
import { invalidState, notFound, validationFailed } from '../shared/http/response'

// What the handlers of the artifacts and the items refuse in a request: a record that is not there,
// a version that it never had, and a change made while a step may run.

/** The answer to a request that names an artifact the mock server does not hold. */
export function artifactNotFound() {
  return notFound('The artifact')
}

/** The answer to a request that names an item the mock server does not hold. */
export function itemNotFound() {
  return notFound('The item')
}

/** The answer to a read of a record at a version that it never had. */
export function versionNotFound() {
  return notFound('The version')
}

/** The answer to a restore that names a version the record never had. */
export function invalidRestoreVersion() {
  return validationFailed([{ field: 'version', message: 'No such version.' }])
}

const stepMayRunMessage =
  'A version is restored and an item is deleted only while no run of the project is queued or ' +
  'running.'

/**
 * The answer that refuses a restore or a deletion while a run of the project is queued or running,
 * as the API does: a step may then write the same records. Null when the change may go on.
 */
export function refuseWhileStepMayRun(projectId: string) {
  const hasQueuedOrRunningRun = allRuns().some(
    (run) => run.project_id === projectId && isQueuedOrRunning(run.status),
  )
  return hasQueuedOrRunningRun ? invalidState(stepMayRunMessage) : null
}
