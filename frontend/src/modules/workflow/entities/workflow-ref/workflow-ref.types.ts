/**
 * Which definition of which workflow: the name that a run stores as `workflow_name`, and the
 * version, left out for the current one.
 */
export interface WorkflowRef {
  name: string
  version?: number
}
