import { RouteParam } from './route-params.types'

/**
 * The parameters that name what the reader beside a page shows; the page has the reader open while
 * its query holds one of them.
 */
export const readerRouteParams = [
  RouteParam.Reader,
  RouteParam.Group,
  RouteParam.Document,
  RouteParam.Folder,
  RouteParam.Item,
] as const
