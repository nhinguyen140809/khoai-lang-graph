import type { WorkflowRef } from './workflow-ref.types'

/**
 * The workflow that answers a message of the user about the app, as its current definition is asked
 * for: its one agent works beside the agents of the requirements workflow, such as in the rail of
 * the work area.
 */
export const assistanceWorkflowRef: WorkflowRef = { name: 'assistance' }
