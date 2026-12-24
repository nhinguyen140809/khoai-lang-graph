import {
  type Artifact,
  type ArtifactItem,
  type ChangeReason,
  type Revision,
} from '@/modules/artifact/entities'
import type { ContentValues } from '@/modules/workflow/entities'

import { mockNow } from '../shared/db'
import { allItems, findArtifact } from './artifacts.lookup'
import { artifactOverrides, itemOverrides } from './artifacts.store'
import type { ArtifactChangeSet, ItemChangeSet } from './artifacts.types'
import { userOrigin } from './origins.utils'

// What the user does to the artifacts and the items in the mock server, a restore or a deletion:
// each change gives a record a new version and keeps the versions before it.

function revisionOf(
  version: number,
  reason: ChangeReason,
  content: ContentValues,
  createdAt: string,
): Revision {
  return { version, change_reason: reason, changed_by: userOrigin, created_at: createdAt, content }
}

// The version fields of an override, which an item and an artifact share: the new version, when it was
// made, and the revision of the change first in the versions of the record.
function nextVersion(
  version: number,
  reason: ChangeReason,
  content: ContentValues,
  history: Revision[],
) {
  const updatedAt = mockNow()
  return {
    version,
    updated_at: updatedAt,
    history: [revisionOf(version, reason, content, updatedAt), ...history],
  }
}

// The fields of an item that a change can set, as the item has them now.
function fieldsOf(item: ArtifactItem) {
  return {
    content: item.content,
    review_status: item.review_status,
    parent_item_id: item.parent_item_id,
    position: item.position,
    deleted: false,
  }
}

/** Gives an item a new version made by the user, with the fields of `change`. */
export function changeItem(item: ArtifactItem, change: ItemChangeSet, reason: ChangeReason) {
  const overrides = itemOverrides.get()
  const before = overrides[item.id]
  itemOverrides.set({
    ...overrides,
    [item.id]: {
      ...fieldsOf(item),
      ...change,
      ...nextVersion(
        item.version + 1,
        reason,
        change.content ?? item.content,
        before?.history ?? [],
      ),
    },
  })
}

// The version of each item of an artifact, by item id, as the items are now.
function itemVersionsOf(artifactId: string): Record<string, number> {
  return Object.fromEntries(
    allItems()
      .filter(({ artifact_id }) => artifact_id === artifactId)
      .map(({ id, version }) => [id, version]),
  )
}

/**
 * Gives an artifact a new version made by the user, with the fields of `change`. The new version
 * remembers the version of each item, so that restoring it can bring the items back.
 */
export function changeArtifact(
  artifact: Artifact,
  change: ArtifactChangeSet,
  reason: ChangeReason,
) {
  const overrides = artifactOverrides.get()
  artifactOverrides.set({
    ...overrides,
    [artifact.id]: {
      title: artifact.title,
      summary: artifact.summary,
      content: artifact.content,
      review_status: artifact.review_status,
      ...change,
      ...nextVersion(
        artifact.version + 1,
        reason,
        change.content ?? artifact.content,
        overrides[artifact.id]?.history ?? [],
      ),
      itemVersionsAt: {
        ...overrides[artifact.id]?.itemVersionsAt,
        [artifact.version + 1]: itemVersionsOf(artifact.id),
      },
    },
  })
}

/**
 * Gives the artifact of an item a new version, as the API does when its items are added, removed,
 * reordered or changed. A request that changes several items calls it once.
 */
export function recordArtifactChange(artifactId: string, reason: ChangeReason) {
  const artifact = findArtifact(artifactId)
  if (artifact !== undefined) changeArtifact(artifact, {}, reason)
}
