import type { ArtifactItem } from '@/modules/artifact/entities'
import type { useItemLinks } from '@/modules/trace/entities'

import type { useItemPage } from './hooks/useItemPage'

/** The ways to move from an item to a neighbor in its document. */
export type ItemMove = 'previous' | 'next'

/** What the parts of the page of an item read: the item, its page and its links. */
export interface ItemPageContextValue {
  projectId: string
  record: ArtifactItem
  page: ReturnType<typeof useItemPage>
  links: ReturnType<typeof useItemLinks>
}
