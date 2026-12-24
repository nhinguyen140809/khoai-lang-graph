import { apiEndpoints } from '@/shared/api/endpoints'
import { HttpHeader, HttpStatus } from '@/shared/api/http'
import type { RejectedRequestCase } from '@/test/suites'

import { projectIds } from '../../../shared/db'
import { artifactFixtureByKind } from '../../fixtures/artifacts.fixtures'

const analysis = artifactFixtureByKind(projectIds.mentor, 'requirements_analysis')
const artifactPath = apiEndpoints.artifact.path({ artifactId: analysis.id })
const readAnalysis = { [HttpHeader.IfMatch]: String(analysis.version) }

/** A request the handlers refuse, and the status and code of the answer. */
export const artifactRejectedCases: RejectedRequestCase[] = [
  {
    name: 'refuses a read of an unknown artifact',
    method: 'GET',
    path: apiEndpoints.artifact.path({ artifactId: 'missing' }),
    status: HttpStatus.NotFound,
    answer: { code: 'not_found' },
  },
  {
    name: 'refuses a read of the artifacts of an unknown project',
    method: 'GET',
    path: apiEndpoints.projectArtifacts.path({ projectId: 'missing' }),
    status: HttpStatus.NotFound,
    answer: { code: 'not_found' },
  },
  {
    name: 'refuses a read of a version that never existed',
    method: 'GET',
    path: `${artifactPath}?version=9`,
    status: HttpStatus.NotFound,
    answer: { code: 'not_found' },
  },
  {
    name: 'refuses a restore of a version that never existed',
    method: 'POST',
    path: `${artifactPath}/restore`,
    body: { version: 9 },
    headers: readAnalysis,
    status: HttpStatus.UnprocessableContent,
    answer: { code: 'validation_failed' },
  },
  {
    name: 'refuses a restore while a run is running',
    page: '/?mock-run-status=running',
    method: 'POST',
    path: `${artifactPath}/restore`,
    body: { version: 1 },
    headers: readAnalysis,
    status: HttpStatus.Conflict,
    answer: { code: 'invalid_state' },
  },
  {
    name: 'refuses a restore from a version the artifact no longer has',
    method: 'POST',
    path: `${artifactPath}/restore`,
    body: { version: 1 },
    headers: { [HttpHeader.IfMatch]: String(analysis.version - 1) },
    status: HttpStatus.Conflict,
    answer: { code: 'version_conflict' },
  },
  {
    name: 'refuses a read of the versions of an artifact when the scenario answers an error',
    page: '/?mock-revisions=error',
    method: 'GET',
    path: `${artifactPath}/revisions`,
    status: HttpStatus.InternalServerError,
    answer: { code: 'internal_error' },
  },
  {
    name: 'refuses a read of the versions of an unknown artifact',
    method: 'GET',
    path: apiEndpoints.artifactRevisions.path({ artifactId: 'missing' }),
    status: HttpStatus.NotFound,
    answer: { code: 'not_found' },
  },
]

/** A scenario of the page, the path it changes, and the status it answers with. */
export const scenarioCases = [
  {
    name: 'refuses an error',
    page: '/?mock-artifacts=error',
    path: apiEndpoints.projectArtifacts.path({ projectId: projectIds.mentor }),
    status: HttpStatus.InternalServerError,
  },
  {
    name: 'refuses an error of one artifact',
    page: '/?mock-artifact=error',
    path: artifactPath,
    status: HttpStatus.InternalServerError,
  },
  {
    name: 'refuses an error of the artifact kinds',
    page: '/?mock-artifact-kinds=error',
    path: apiEndpoints.artifactKinds.path(),
    status: HttpStatus.InternalServerError,
  },
]

export { analysis, readAnalysis }
