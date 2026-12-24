import { http, HttpResponse } from 'msw'

import { apiEndpoints } from '@/shared/api/endpoints'

import { pathParam, readBodyFields } from '../../shared/http/request'
import { invalidState, noContent } from '../../shared/http/response'
import { answerScenario } from '../../shared/scenario'
import { changeItem, recordArtifactChange } from '../artifacts.changes'
import { childrenOf, findItem, findItemWithDeleted, itemRevisions } from '../artifacts.lookup'
import {
  invalidRestoreVersion,
  itemNotFound,
  refuseStaleVersion,
  refuseWhileStepMayRun,
} from '../artifacts.problems'

/** The endpoints by which the user deletes an item or makes an old version of it current again. */
export const itemVersionHandlers = [
  http.delete(apiEndpoints.item.pattern, async ({ params, request }) => {
    await answerScenario('delete-item')
    const item = findItem(pathParam(params, 'itemId'))
    if (item === undefined) return itemNotFound()
    const refused = refuseWhileStepMayRun(item.project_id) ?? refuseStaleVersion(request, item)
    if (refused !== null) return refused
    if (childrenOf(item.artifact_id, item.id).length > 0) {
      return invalidState('The item still holds items; move or delete them first.')
    }
    changeItem(item, { deleted: true }, 'deleted')
    recordArtifactChange(item.artifact_id, 'deleted')
    return noContent()
  }),

  http.post(apiEndpoints.itemRestore.pattern, async ({ params, request }) => {
    await answerScenario('restore-item')
    const item = findItemWithDeleted(pathParam(params, 'itemId'))
    if (item === undefined) return itemNotFound()
    const refused = refuseWhileStepMayRun(item.project_id) ?? refuseStaleVersion(request, item)
    if (refused !== null) return refused
    const { version } = await readBodyFields(request)
    const target = itemRevisions(item).find((entry) => entry.version === version)
    if (target === undefined) return invalidRestoreVersion()
    changeItem(item, { content: target.content, deleted: false }, 'restored')
    recordArtifactChange(item.artifact_id, 'restored')
    return HttpResponse.json(findItem(item.id))
  }),
]
