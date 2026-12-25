import { http } from 'msw'

import {
  artifactFixtureByKind,
  itemFixtureByKey,
} from '@/mocks/artifacts/fixtures/artifacts.fixtures'
import { projectIds } from '@/mocks/shared/db'
import { emptyResponse } from '@/mocks/shared/http/response'
import { apiEndpoints } from '@/shared/api/endpoints'
import { HttpHeader, HttpMethod, HttpStatus } from '@/shared/api/http'
import { serverErrorOn } from '@/test/msw'
import type { SentRequestCase } from '@/test/suites'

import {
  deleteItem,
  getItem,
  listArtifactItems,
  listNestedArtifactItems,
  listProjectItems,
  restoreItem,
} from '../items.api'

const projectId = projectIds.mentor
export const specification = artifactFixtureByKind(projectId, 'requirement_specification')
/** A requirement of the specification, in a section. */
export const requirement = itemFixtureByKey(projectId, 'REQ-001')
/** A section of the specification that holds requirements. */
const section = itemFixtureByKey(projectId, 'SEC-005')
/** An analyzed requirement of the requirements analysis. */
export const analyzedRequirement = itemFixtureByKey(projectId, 'AR-001')

const artifactItemsPath = apiEndpoints.artifactItems.path({ artifactId: specification.id })
const itemPath = apiEndpoints.item.path({ itemId: requirement.id })

/** A call of the items API, and the request it sends. */
export const sentRequestCases = [
  {
    name: 'lists a page of the items of an artifact',
    call: () => listArtifactItems(specification.id, null, 200),
    request: { method: 'GET', path: `${artifactItemsPath}?limit=200`, body: null },
  },
  {
    name: 'lists the nested items of an artifact',
    call: () => listNestedArtifactItems(specification.id, null, 50),
    request: { method: 'GET', path: `${artifactItemsPath}?shape=tree&limit=50`, body: null },
  },
  {
    name: 'lists the next page of the items of an artifact',
    call: () => listArtifactItems(specification.id, '2', 2),
    request: { method: 'GET', path: `${artifactItemsPath}?limit=2&cursor=2`, body: null },
  },
  {
    name: 'lists the items of an artifact that match every filter, at a version',
    call: () =>
      listArtifactItems(specification.id, null, 50, {
        kind: 'spec_requirement',
        reviewStatus: 'approved',
        parentItemId: 'section-1',
        version: 2,
      }),
    request: {
      method: 'GET',
      path: `${artifactItemsPath}?kind=spec_requirement&review_status=approved&parent_item_id=section-1&version=2&limit=50`,
      body: null,
    },
  },
  {
    name: 'lists the items of a project',
    call: () => listProjectItems(projectId, null, 50),
    request: {
      method: 'GET',
      path: `${apiEndpoints.projectItems.path({ projectId })}?limit=50`,
      body: null,
    },
  },
  {
    name: 'lists the items that match every filter',
    call: () =>
      listProjectItems(projectId, null, 50, {
        kind: 'spec_requirement',
        reviewStatus: 'approved',
        runId: 'run-1',
        text: 'mentor',
      }),
    request: {
      method: 'GET',
      path: `${apiEndpoints.projectItems.path({ projectId })}?kind=spec_requirement&review_status=approved&run_id=run-1&q=mentor&limit=50`,
      body: null,
    },
  },
  {
    name: 'reads an item',
    call: () => getItem(requirement.id),
    request: { method: 'GET', path: itemPath, body: null },
  },
  {
    name: 'reads an item at a version',
    call: () => getItem(requirement.id, 1),
    request: { method: 'GET', path: `${itemPath}?version=1`, body: null },
  },
  {
    name: 'deletes an item',
    call: () => deleteItem(requirement.id, requirement.version),
    request: {
      method: 'DELETE',
      path: itemPath,
      body: null,
      headers: { [HttpHeader.IfMatch]: String(requirement.version) },
    },
  },
  {
    name: 'restores a version of an item',
    call: () => restoreItem(requirement.id, 1, requirement.version),
    request: {
      method: 'POST',
      path: `${itemPath}/restore`,
      body: { version: 1 },
      headers: { [HttpHeader.IfMatch]: String(requirement.version) },
    },
  },
] satisfies SentRequestCase[]

/** A call, the handler that refuses it, and the error it throws. */
export const apiErrorCases = [
  {
    name: 'a failed read of the items of an artifact',
    refuse: () => serverErrorOn(HttpMethod.Get, apiEndpoints.artifactItems.pattern),
    call: () => listArtifactItems(specification.id, null, 200),
    error: {
      status: HttpStatus.InternalServerError,
      code: null,
      message: 'Failed to load the items of the artifact (HTTP 500)',
    },
  },
  {
    name: 'a deletion of a section that still holds items',
    refuse: () => http.delete(apiEndpoints.item.pattern, () => emptyResponse(HttpStatus.Conflict)),
    call: () => deleteItem(section.id, section.version),
    error: {
      status: HttpStatus.Conflict,
      code: null,
      message: 'Failed to delete the item (HTTP 409)',
    },
  },
]
