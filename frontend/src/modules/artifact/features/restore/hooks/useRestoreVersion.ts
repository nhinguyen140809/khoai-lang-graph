'use client'

import { useMutation, type UseMutationResult, useQueryClient } from '@tanstack/react-query'

import {
  type Artifact,
  artifactDetailQuery,
  type ArtifactItem,
  itemDetailQuery,
  restoreArtifact,
  restoreItem,
  useApplyRecordChange,
  useReloadArtifacts,
} from '@/modules/artifact/entities'
import { isVersionConflict } from '@/shared/api/error'

/**
 * Restores a version of a record from the version the user reads, the one in the cache: the
 * answer replaces the detail and the artifacts and items load again. A record that moved on since
 * answers a version conflict, and the records load again so that the newest version shows.
 */
export function useRestoreVersion(
  target: { type: 'item' | 'artifact'; id: string },
  { onChanged }: { onChanged: () => Promise<void> | void },
): UseMutationResult<ArtifactItem | Artifact, Error, number> {
  const queryClient = useQueryClient()
  const applyRecordChange = useApplyRecordChange()
  const reloadArtifacts = useReloadArtifacts()

  return useMutation({
    mutationFn: async (version: number): Promise<ArtifactItem | Artifact> => {
      if (target.type === 'item') {
        const read = await queryClient.query({ ...itemDetailQuery(target.id), staleTime: 'static' })
        return restoreItem(target.id, version, read.version)
      }
      const read = await queryClient.query({
        ...artifactDetailQuery(target.id),
        staleTime: 'static',
      })
      return restoreArtifact(target.id, version, read.version)
    },
    onSuccess: async (saved) => {
      await applyRecordChange(
        target.type === 'item'
          ? { type: 'item', record: saved as ArtifactItem }
          : { type: 'artifact', record: saved as Artifact },
      )
      await onChanged()
    },
    onError: async (error) => {
      if (isVersionConflict(error)) await reloadArtifacts()
    },
  })
}
