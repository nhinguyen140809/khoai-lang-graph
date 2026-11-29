import type { WorkMode } from './route-params.types'

/** The value of the query parameter of the page that names the chat. */
const chatValue = 'chat'

/** The mode of the work area named by a value of the query of the page; anything else, and no value, is the playground, which a project opens on. */
export function workModeOf(value: string | null): WorkMode {
  return value === chatValue ? 'chat' : 'playground'
}

/** The value of the query of the page that names a mode of the work area; null for the playground, which needs none. */
export function workValueOf(mode: WorkMode): string | null {
  return mode === 'chat' ? chatValue : null
}
