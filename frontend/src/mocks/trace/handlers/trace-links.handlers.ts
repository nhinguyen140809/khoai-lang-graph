import { http, HttpResponse } from 'msw'

import { apiEndpoints } from '@/shared/api/endpoints'

import { findProject } from '../../projects/projects.lookup'
import { projectNotFound } from '../../projects/projects.problems'
import { hasMatchingParam, pathParam, queryOf } from '../../shared/http/request'
import { emptyPage, paginate } from '../../shared/http/response'
import { answerScenario } from '../../shared/scenario'
import { projectTraceLinks } from '../lookup/trace-links.lookup'

/** The endpoints of the trace links of a project. */
export const traceLinkHandlers = [
  http.get(apiEndpoints.projectTraceLinks.pattern, async ({ params, request }) => {
    const scenario = await answerScenario('trace-links')
    const projectId = pathParam(params, 'projectId')
    if (findProject(projectId) === undefined) return projectNotFound()
    if (scenario === 'empty') return HttpResponse.json(emptyPage)
    const query = queryOf(request)
    const found = projectTraceLinks(projectId).filter(
      (link) =>
        hasMatchingParam(query, 'link_type', link.link_type) &&
        hasMatchingParam(query, 'source_item_id', link.source_item_id) &&
        hasMatchingParam(query, 'target_item_id', link.target_item_id),
    )
    return HttpResponse.json(paginate(found, request))
  }),
]
