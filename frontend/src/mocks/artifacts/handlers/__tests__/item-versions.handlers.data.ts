import { apiEndpoints } from '@/shared/api/endpoints'
import { HttpStatus } from '@/shared/api/http'
import type { RejectedRequestCase } from '@/test/suites'

import { analyzedRequirement, discoverySection, mentorRequirement } from './items.handlers.data'

export const analyzedPath = apiEndpoints.item.path({ itemId: analyzedRequirement.id })
const sectionPath = apiEndpoints.item.path({ itemId: discoverySection.id })
const requirementPath = apiEndpoints.item.path({ itemId: mentorRequirement.id })

/** A restore or a deletion the handlers refuse, and the status and code of the answer. */
export const itemVersionRejectedCases: RejectedRequestCase[] = [
  {
    name: 'refuses a restore while a run is running',
    page: '/?mock-run-status=running',
    method: 'POST',
    path: `${requirementPath}/restore`,
    body: { version: 1 },
    status: HttpStatus.Conflict,
    answer: { code: 'invalid_state' },
  },
  {
    name: 'refuses a deletion while a run is running',
    page: '/?mock-run-status=running',
    method: 'DELETE',
    path: requirementPath,
    status: HttpStatus.Conflict,
    answer: { code: 'invalid_state' },
  },
  {
    name: 'refuses a deletion of a section that still holds items',
    method: 'DELETE',
    path: sectionPath,
    status: HttpStatus.Conflict,
    answer: { code: 'invalid_state' },
  },
  {
    name: 'refuses a deletion of an unknown item',
    method: 'DELETE',
    path: apiEndpoints.item.path({ itemId: 'missing' }),
    status: HttpStatus.NotFound,
    answer: { code: 'not_found' },
  },
  {
    name: 'refuses a restore of a version that never existed',
    method: 'POST',
    path: `${analyzedPath}/restore`,
    body: { version: 9 },
    status: HttpStatus.UnprocessableContent,
    answer: { code: 'validation_failed' },
  },
]
