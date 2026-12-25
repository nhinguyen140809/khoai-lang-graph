import { authHandlers } from './account/auth.handlers'
import { meHandlers } from './account/me.handlers'
import { sessionHandlers } from './account/sessions.handlers'
import { artifactHandlers } from './artifacts/handlers/artifacts.handlers'
import { itemVersionHandlers } from './artifacts/handlers/item-versions.handlers'
import { itemHandlers } from './artifacts/handlers/items.handlers'
import { exportHandlers } from './exports/exports.handlers'
import { interruptHandlers } from './interrupts/interrupts.handlers'
import { messageHandlers } from './messages/messages.handlers'
import { modelSettingHandlers } from './model-settings/model-settings.handlers'
import { modelHandlers } from './models/models.handlers'
import { projectHandlers } from './projects/projects.handlers'
import { directiveHandlers } from './runs/handlers/directives.handlers'
import { runStateHandlers } from './runs/handlers/run-state.handlers'
import { runHandlers } from './runs/handlers/runs.handlers'
import { sourceHandlers } from './sources/sources.handlers'
import { threadHandlers } from './threads/threads.handlers'
import { chainHandlers } from './trace/handlers/chains.handlers'
import { traceLinkHandlers } from './trace/handlers/trace-links.handlers'
import { traceabilityHandlers } from './trace/handlers/traceability.handlers'
import { usageHandlers } from './usage/usage.handlers'
import { userSettingHandlers } from './user-settings/user-settings.handlers'
import { artifactKindHandlers } from './workflow/artifact-kinds.handlers'
import { workflowHandlers } from './workflow/workflow.handlers'

/**
 * The handlers of every endpoint of the API that both the worker of the browser and the server of
 * the unit tests answer. A resource is added here once.
 */
export const apiHandlers = [
  ...authHandlers,
  ...meHandlers,
  ...sessionHandlers,
  ...userSettingHandlers,
  ...modelHandlers,
  ...modelSettingHandlers,
  ...usageHandlers,
  ...projectHandlers,
  ...workflowHandlers,
  ...artifactKindHandlers,
  ...artifactHandlers,
  ...itemHandlers,
  ...itemVersionHandlers,
  ...exportHandlers,
  ...sourceHandlers,
  ...traceLinkHandlers,
  ...chainHandlers,
  ...traceabilityHandlers,
  ...threadHandlers,
  ...messageHandlers,
  ...runHandlers,
  ...runStateHandlers,
  ...directiveHandlers,
  ...interruptHandlers,
]
