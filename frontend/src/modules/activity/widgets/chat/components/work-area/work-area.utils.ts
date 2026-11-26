import { queryStringOf } from '@/shared/lib/url'
import { RouteParam, type WorkMode } from '@/shared/routes'

/**
 * The address of the page with the work area in a mode: the query of the page keeps every other
 * parameter, such as the one that names what the reader beside the chat shows, and the parameter of
 * the mode is set for the playground or left out for the chat.
 */
export function workAddressOf(pathname: string, params: URLSearchParams, mode: WorkMode): string {
  const next = new URLSearchParams(params)
  if (mode === 'playground') next.set(RouteParam.Work, 'playground')
  else next.delete(RouteParam.Work)
  return `${pathname}${queryStringOf(next)}`
}
