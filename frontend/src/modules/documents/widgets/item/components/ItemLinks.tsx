'use client'

import { ItemLinkLine } from '@/modules/documents/entities'
import type { useItemLinks } from '@/modules/trace/entities'
import { ErrorState } from '@/shared/components/state'

import { itemPageMessages } from '../item-page.constants'

/** The link line, with its own error state; nothing while it loads. */
export function ItemLinkLineBlock({
  projectId,
  links,
}: {
  projectId: string
  links: ReturnType<typeof useItemLinks>
}) {
  if (links.state !== 'success' || links.count === 0) return null
  return <ItemLinkLine projectId={projectId} links={links} />
}

/** The error of the links block, with its way to try again. */
export function LinkLineError({ onRetry }: { onRetry: () => void }) {
  return <ErrorState size="compact" message={itemPageMessages.linksLoadError} onRetry={onRetry} />
}
