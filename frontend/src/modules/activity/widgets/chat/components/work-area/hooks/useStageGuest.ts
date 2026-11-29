import { useItem, useItemSchema } from '@/modules/artifact/entities'
import { avatarOf, itemTitle } from '@/modules/workflow/entities'

import type { StageGuest } from '../work-area.types'

/**
 * The persona that the work is about: the item of this id when its kind has an avatar, with its
 * name and the face chosen for it. Null without an id, for an item of another kind, and while the
 * item loads.
 */
export function useStageGuest(itemId: string | undefined): StageGuest | null {
  const item = useItem(itemId ?? '', undefined, { isEnabled: itemId !== undefined })
  const record = itemId === undefined ? undefined : item.data
  const { schema } = useItemSchema(record)
  if (record === undefined || schema?.['x-ui-avatar'] === undefined) return null

  return {
    seed: record.key,
    name: itemTitle(schema, record),
    spec: avatarOf(schema, record.content),
  }
}
