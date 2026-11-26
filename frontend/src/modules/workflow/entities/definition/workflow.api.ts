import { apiEndpoints } from '@/shared/api/endpoints'
import { apiRequest } from '@/shared/api/request'
import { pathWithQuery } from '@/shared/lib/url'

import type { WorkflowRef } from '../workflow-ref/workflow-ref.types'
import { type WorkflowDefinition, workflowDefinitionSchema } from './workflow-definition.types'

// TODO: switch to the generated client in src/shared/api/generated/ once it is generated.

/**
 * The workflow definition: the current one of the requirements workflow, or that of the workflow
 * that `workflow` names, at its version, such as the one a run ran with, or the current one without
 * a version.
 */
export function getWorkflowDefinition(workflow?: WorkflowRef): Promise<WorkflowDefinition> {
  return apiRequest(
    pathWithQuery(apiEndpoints.workflowDefinition.path(), {
      version: workflow?.version,
      name: workflow?.name,
    }),
    workflowDefinitionSchema,
    { action: 'load the workflow' },
  )
}
