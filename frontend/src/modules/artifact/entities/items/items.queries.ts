import { queryOptions } from '@tanstack/react-query'

import { getItem } from './items.api'
import { itemKeys } from './items.keys'

/** The query of one item; with `version`, of the item as it was at that version. */
export function itemDetailQuery(itemId: string, version?: number) {
  return queryOptions({
    queryKey: itemKeys.detail(itemId, version),
    queryFn: () => getItem(itemId, version),
  })
}
