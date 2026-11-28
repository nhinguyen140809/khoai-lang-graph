import type { WorkMode } from './route-params.types'

/** The value of the query parameter of the page that names the playground. */
const playgroundValue = 'playground'

/** The mode of the work area named by a value of the query of the page; anything else, and no value, is the chat. */
export function workModeOf(value: string | null): WorkMode {
  return value === playgroundValue ? 'playground' : 'chat'
}
