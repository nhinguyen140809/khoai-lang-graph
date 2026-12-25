import { queryOptions } from '@tanstack/react-query'

import { getArtifact } from './artifacts.api'
import { artifactKeys } from './artifacts.keys'

/** The query of one artifact; with `version`, of the artifact as it was at that version. */
export function artifactDetailQuery(artifactId: string, version?: number) {
  return queryOptions({
    queryKey: artifactKeys.detail(artifactId, version),
    queryFn: () => getArtifact(artifactId, version),
  })
}
