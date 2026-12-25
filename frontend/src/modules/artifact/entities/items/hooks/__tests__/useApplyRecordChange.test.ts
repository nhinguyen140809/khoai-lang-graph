import { waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import {
  artifactFixtureByKind,
  itemFixtureByKey,
} from '@/mocks/artifacts/fixtures/artifacts.fixtures'
import { projectIds } from '@/mocks/shared/db'
import { renderHookWithProviders } from '@/test/render'

import { getArtifact, restoreArtifact } from '../../../artifacts/artifacts.api'
import { useArtifact, useProjectArtifacts } from '../../../artifacts/hooks/useArtifactQueries'
import { restoreItem } from '../../items.api'
import { useApplyRecordChange } from '../useApplyRecordChange'
import { useItem } from '../useItemQueries'

const projectId = projectIds.mentor

describe('useApplyRecordChange', () => {
  it('puts the answer in the detail key of a record, and loads the lists again', async () => {
    const item = itemFixtureByKey(projectId, 'AR-001')
    const analysis = artifactFixtureByKind(projectId, 'requirements_analysis')

    const { result } = renderHookWithProviders(() => ({
      apply: useApplyRecordChange(),
      item: useItem(item.id),
      artifact: useArtifact(analysis.id),
      list: useProjectArtifacts(projectId),
    }))

    await waitFor(() => {
      expect(result.current.item.data).toBeDefined()
      expect(result.current.artifact.data).toBeDefined()
      expect(result.current.list.isSuccess).toBe(true)
    })
    const listLoadedAt = result.current.list.dataUpdatedAt

    const restoredItem = await restoreItem(item.id, item.version, item.version)
    await result.current.apply({ type: 'item', record: restoredItem })
    await waitFor(() => {
      expect(result.current.item.data?.version).toBe(item.version + 1)
    })

    // The restore of the item gave the analysis a new version: the restore reads the one it has now.
    const analysisNow = await getArtifact(analysis.id)
    const restoredArtifact = await restoreArtifact(
      analysis.id,
      analysis.version,
      analysisNow.version,
    )
    await result.current.apply({ type: 'artifact', record: restoredArtifact })
    await waitFor(() => {
      expect(result.current.artifact.data?.version).toBe(restoredArtifact.version)
    })

    await waitFor(() => {
      expect(result.current.list.dataUpdatedAt).toBeGreaterThan(listLoadedAt)
    })
  })
})
