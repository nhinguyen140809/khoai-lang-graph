import type { WorkflowRef } from '../../workflow-ref/workflow-ref.types'
import type { WorkflowDefinition } from '../workflow-definition.types'
import { useDefinitionQuery } from './useDefinitionQuery'

/** The `select` of a hook that wants the definition itself, with no part of it picked out. */
function selectDefinition(definition: WorkflowDefinition) {
  return definition
}

/**
 * The definition of the workflow that `workflow` names, at its version or the current one without
 * a version; the current one of the requirements workflow without `workflow`.
 */
export function useWorkflowDefinition(workflow?: WorkflowRef) {
  return useDefinitionQuery(workflow, selectDefinition)
}
